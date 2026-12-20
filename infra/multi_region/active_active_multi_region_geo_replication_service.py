"""Execution service for R41-F36 (Active-Active Multi-Region Geo-Replication)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from core.prod_kernel import (
    GENESIS_CHECKSUM,
    CloudEventEnvelope,
    PersistedFeatureRecord,
    canonical_json,
    compute_audit_checksum,
    sha256_hex,
    utc_now_iso,
)
from infra.multi_region.active_active_multi_region_geo_replication_adapter import (
    MultiRegionGeoRepository,
    compute_routing_table_digest,
    reconcile_geo_quorum,
    validate_geo_topology,
)
from infra.multi_region.active_active_multi_region_geo_replication_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    GeoReplicateRequest,
    GeoReplicateResponse,
    MultiRegionCreateRequest,
    MultiRegionListResponse,
    MultiRegionRunResponse,
    MultiRegionUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class MultiRegionGeoService:
    """Tenant-isolated active-active multi-region geo-replication shard directory."""

    def __init__(self, repository: Optional[MultiRegionGeoRepository] = None) -> None:
        self.repository = repository or MultiRegionGeoRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> MultiRegionRunResponse:
        p = json.loads(record.payload_json)
        replicas = [str(r) for r in p.get("replica_regions", [])]
        ttfb = float(p.get("edge_ttfb_ms", 42.0))
        total_nodes = 1 + len(replicas)
        return MultiRegionRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            home_region=str(p.get("home_region", "")),
            replica_regions=replicas,
            consistency_mode=str(p.get("consistency_mode", "crdt_active_active")),
            edge_ttfb_ms=ttfb,
            ttfb_sla_met=ttfb < 80.0,
            quorum_size=(total_nodes // 2) + 1,
            routing_table_sha256=str(p.get("routing_table_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_shard(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: MultiRegionCreateRequest,
    ) -> tuple[MultiRegionRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        home, replicas = validate_geo_topology(
            request.home_region, request.replica_regions
        )
        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier shard entry."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        routing_sha = compute_routing_table_digest(
            tenant_id=tenant_id,
            home_region=home,
            replica_regions=replicas,
            consistency_mode=request.consistency_mode,
        )
        run_id = f"f36-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "home_region": home,
            "replica_regions": replicas,
            "consistency_mode": request.consistency_mode,
            "edge_ttfb_ms": request.edge_ttfb_ms,
            "routing_table_sha256": routing_sha,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="replicated",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="replicated",
            payload_json=payload_json,
            audit_checksum=checksum,
            version=1,
            deleted_at=None,
            created_at=now,
            updated_at=now,
        )
        await self.repository.create(record)
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=run_id,
            units=1 + len(replicas),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_shards(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> MultiRegionListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return MultiRegionListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_shard(self, *, tenant_id: str, run_id: str) -> MultiRegionRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Regional shard '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_shard(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: MultiRegionUpdateRequest,
    ) -> MultiRegionRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Regional shard '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        home = str(payload.get("home_region", "eu-central-1"))
        if request.replica_regions is not None:
            _, replicas = validate_geo_topology(home, request.replica_regions)
            payload["replica_regions"] = replicas
            payload["routing_table_sha256"] = compute_routing_table_digest(
                tenant_id=tenant_id,
                home_region=home,
                replica_regions=replicas,
                consistency_mode=str(
                    payload.get("consistency_mode", "crdt_active_active")
                ),
            )
        if request.edge_ttfb_ms is not None:
            payload["edge_ttfb_ms"] = request.edge_ttfb_ms

        next_status: str = (
            request.status_override
            if request.status_override is not None
            else existing.status
        )
        payload_json = canonical_json(payload)
        next_checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=next_status,
            version=existing.version + 1,
            payload_json=payload_json,
            previous_checksum=existing.audit_checksum,
        )
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=next_status,
            payload_json=payload_json,
            audit_checksum=next_checksum,
        )
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def delete_shard(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "deleted": True,
            "id": run_id,
            "tenant_id": tenant_id,
            "usage_refunded": False,
        }

    async def replicate_quorum(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: GeoReplicateRequest,
    ) -> GeoReplicateResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Regional shard '{run_id}' not found.")
        result = reconcile_geo_quorum(
            run_id=record.id,
            tenant_id=tenant_id,
            replicas=request.replicas,
            quorum_size=request.quorum_size,
        )
        return GeoReplicateResponse(**result)

    def health_status(self, tenant_id: str) -> dict[str, Any]:
        breaker = self.repository.breaker_for(tenant_id)
        degraded = tenant_id in self.repository.degraded_tenants
        return {
            "feature_id": FEATURE_ID,
            "schema_version": CONTRACT_VERSION,
            "status": "degraded" if degraded else "healthy",
            "circuit_state": breaker.state.value,
            "failure_count": breaker.failure_count,
            "otel_buffered_spans": self.repository.otel_buffer.count,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Regional shard '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "geodns.routed",
                {
                    "run_id": record.id,
                    "home_region": payload.get("home_region"),
                    "replica_regions": payload.get("replica_regions"),
                },
            ),
            (
                "quorum.synced",
                {
                    "run_id": record.id,
                    "status": record.status,
                    "audit_checksum": record.audit_checksum,
                },
            ),
        ]
        for stage, data in stages:
            envelope = CloudEventEnvelope(
                source=CANONICAL_ROUTE,
                type=EVENT_TYPE,
                subject=record.id,
                data={"stage": stage, "tenant_id": tenant_id, **data},
            )
            yield envelope.to_sse_frame()


_SERVICE_INSTANCE: Optional[MultiRegionGeoService] = None


def get_multi_region_service() -> MultiRegionGeoService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = MultiRegionGeoService()
    return _SERVICE_INSTANCE


def reset_multi_region_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
