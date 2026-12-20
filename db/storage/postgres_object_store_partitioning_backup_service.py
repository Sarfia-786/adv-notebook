"""Execution service for R41-F17 (Postgres/Object-Store Partitioning & Backup)."""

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
from db.storage.postgres_object_store_partitioning_backup_adapter import (
    StoragePartitionRepository,
    compute_backup_manifest_digest,
    compute_tenant_shard,
    validate_object_store_uri,
)
from db.storage.postgres_object_store_partitioning_backup_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    StoragePartitionCreateRequest,
    StoragePartitionListResponse,
    StoragePartitionRunResponse,
    StoragePartitionUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class StoragePartitionService:
    """Tenant-isolated deterministic storage partitioning and backup catalog service."""

    def __init__(self, repository: Optional[StoragePartitionRepository] = None) -> None:
        self.repository = repository or StoragePartitionRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> StoragePartitionRunResponse:
        p = json.loads(record.payload_json)
        return StoragePartitionRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            catalog_name=str(p.get("catalog_name", "")),
            shard_count=int(p.get("shard_count", 16)),
            assigned_shard=int(p.get("assigned_shard", 0)),
            partition_key=str(p.get("partition_key", "")),
            time_bucket=str(p.get("time_bucket", "")),
            retention_days=int(p.get("retention_days", 365)),
            object_store_uri=str(p.get("object_store_uri", "")),
            backup_mode=str(p.get("backup_mode", "incremental")),
            estimated_rows=int(p.get("estimated_rows", 0)),
            backup_manifest_sha256=str(p.get("backup_manifest_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_partition(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: StoragePartitionCreateRequest,
    ) -> tuple[StoragePartitionRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        safe_uri = validate_object_store_uri(request.object_store_uri)
        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier storage partition."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        assigned_shard = compute_tenant_shard(tenant_id, request.shard_count)
        partition_key = (
            f"p_{assigned_shard:04d}_{request.time_bucket.replace('-', '_')}"
        )
        manifest_digest = compute_backup_manifest_digest(
            tenant_id=tenant_id,
            partition_key=partition_key,
            object_store_uri=safe_uri,
            backup_mode=request.backup_mode,
            retention_days=request.retention_days,
            estimated_rows=request.estimated_rows,
        )
        run_id = f"f17-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "catalog_name": request.catalog_name,
            "shard_count": request.shard_count,
            "assigned_shard": assigned_shard,
            "partition_key": partition_key,
            "time_bucket": request.time_bucket,
            "retention_days": request.retention_days,
            "object_store_uri": safe_uri,
            "backup_mode": request.backup_mode,
            "estimated_rows": request.estimated_rows,
            "backup_manifest_sha256": manifest_digest,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="scheduled",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="scheduled",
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
            units=max(1, request.estimated_rows // 100000),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_partitions(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> StoragePartitionListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return StoragePartitionListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_partition(
        self, *, tenant_id: str, run_id: str
    ) -> StoragePartitionRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Storage partition '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_partition(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: StoragePartitionUpdateRequest,
    ) -> StoragePartitionRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Storage partition '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.retention_days is not None:
            payload["retention_days"] = request.retention_days
        if request.backup_mode is not None:
            payload["backup_mode"] = request.backup_mode

        payload["backup_manifest_sha256"] = compute_backup_manifest_digest(
            tenant_id=tenant_id,
            partition_key=str(payload.get("partition_key", "")),
            object_store_uri=str(payload.get("object_store_uri", "")),
            backup_mode=str(payload.get("backup_mode", "incremental")),
            retention_days=int(payload.get("retention_days", 365)),
            estimated_rows=int(payload.get("estimated_rows", 0)),
        )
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

    async def delete_partition(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "deleted": True,
            "id": run_id,
            "tenant_id": tenant_id,
            "usage_refunded": False,
        }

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
            raise NotFoundError(f"Storage partition '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "partition.assigned",
                {
                    "run_id": record.id,
                    "partition_key": payload.get("partition_key"),
                    "assigned_shard": payload.get("assigned_shard"),
                },
            ),
            (
                "backup.manifest_verified",
                {
                    "run_id": record.id,
                    "status": record.status,
                    "backup_manifest_sha256": payload.get("backup_manifest_sha256"),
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


_SERVICE_INSTANCE: Optional[StoragePartitionService] = None


def get_storage_partition_service() -> StoragePartitionService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = StoragePartitionService()
    return _SERVICE_INSTANCE


def reset_storage_partition_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
