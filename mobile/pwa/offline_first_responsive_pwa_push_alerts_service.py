"""Execution service for R41-F34 (Offline-First Responsive PWA & Push Alerts)."""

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
from mobile.pwa.offline_first_responsive_pwa_push_alerts_adapter import (
    PwaSyncRepository,
    compute_cursor_digest,
    compute_next_cursor,
    compute_pwa_sla_met,
    reconcile_mutations_lww,
    validate_push_endpoint_url,
)
from mobile.pwa.offline_first_responsive_pwa_push_alerts_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    PwaSyncCreateRequest,
    PwaSyncListResponse,
    PwaSyncRunResponse,
    PwaSyncUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class PwaSyncService:
    """Tenant-isolated offline-first PWA sync cursor and push alert service."""

    def __init__(self, repository: Optional[PwaSyncRepository] = None) -> None:
        self.repository = repository or PwaSyncRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> PwaSyncRunResponse:
        p: dict[str, Any] = json.loads(record.payload_json)
        raw_endpoint = p.get("push_endpoint_url")
        push_endpoint_url: Optional[str] = (
            str(raw_endpoint) if raw_endpoint is not None else None
        )
        raw_mutations = p.get("queued_mutations")
        mutations_list: list[dict[str, Any]] = (
            list(raw_mutations) if isinstance(raw_mutations, list) else []
        )
        raw_merged = p.get("merged_state")
        merged_state: list[dict[str, Any]] = (
            list(raw_merged) if isinstance(raw_merged, list) else mutations_list
        )
        mutations_count = (
            len(merged_state)
            if merged_state
            else int(p.get("queued_mutations_count", 0))
        )
        return PwaSyncRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            device_id=str(p.get("device_id", "")),
            storage_engine=str(p.get("storage_engine", "opfs")),
            last_cursor=int(p.get("last_cursor", 0)),
            next_cursor=int(p.get("next_cursor", 0)),
            queued_mutations_count=mutations_count,
            conflicts_resolved=int(p.get("conflicts_resolved", 0)),
            merged_state=merged_state,
            push_endpoint_url=push_endpoint_url,
            lighthouse_score=int(p.get("lighthouse_score", 0)),
            pwa_sla_met=bool(p.get("pwa_sla_met", False)),
            cursor_digest_sha256=str(p.get("cursor_digest_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_sync(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: PwaSyncCreateRequest,
    ) -> tuple[PwaSyncRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier PWA sync run."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        validated_endpoint = validate_push_endpoint_url(request.push_endpoint_url)
        next_cursor = compute_next_cursor(
            last_cursor=request.last_cursor,
            mutations=request.queued_mutations,
        )
        pwa_sla_met = compute_pwa_sla_met(request.lighthouse_score)
        raw_mutations_dump: list[dict[str, Any]] = [
            m.model_dump() for m in request.queued_mutations
        ]
        merged_state, conflicts_resolved = reconcile_mutations_lww(
            [], raw_mutations_dump
        )
        cursor_digest = compute_cursor_digest(
            tenant_id=tenant_id,
            device_id=request.device_id,
            storage_engine=request.storage_engine,
            next_cursor=next_cursor,
            mutations=merged_state,
        )
        status: str = "synced" if pwa_sla_met else "reconciling"
        run_id = f"f34-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "device_id": request.device_id,
            "storage_engine": request.storage_engine,
            "last_cursor": request.last_cursor,
            "next_cursor": next_cursor,
            "queued_mutations": merged_state,
            "merged_state": merged_state,
            "conflicts_resolved": conflicts_resolved,
            "queued_mutations_count": len(merged_state),
            "push_endpoint_url": validated_endpoint,
            "lighthouse_score": request.lighthouse_score,
            "pwa_sla_met": pwa_sla_met,
            "cursor_digest_sha256": cursor_digest,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=status,
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status=status,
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
            units=max(1, len(merged_state)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_syncs(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> PwaSyncListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return PwaSyncListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_sync(self, *, tenant_id: str, run_id: str) -> PwaSyncRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"PWA sync run '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_sync(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PwaSyncUpdateRequest,
    ) -> PwaSyncRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"PWA sync run '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        raw_mutations = payload.get("queued_mutations")
        existing_mutations: list[dict[str, Any]] = (
            list(raw_mutations) if isinstance(raw_mutations, list) else []
        )
        additional_dump: list[dict[str, Any]] = [
            m.model_dump() for m in request.additional_mutations
        ]
        merged_state, delta_conflicts = reconcile_mutations_lww(
            existing_mutations, additional_dump
        )
        total_conflicts = int(payload.get("conflicts_resolved", 0)) + delta_conflicts

        current_cursor = int(payload.get("next_cursor", payload.get("last_cursor", 0)))
        next_cursor = compute_next_cursor(
            last_cursor=current_cursor,
            mutations=request.additional_mutations,
        )
        lighthouse_score = int(payload.get("lighthouse_score", 0))
        pwa_sla_met = compute_pwa_sla_met(lighthouse_score)
        cursor_digest = compute_cursor_digest(
            tenant_id=tenant_id,
            device_id=str(payload.get("device_id", "")),
            storage_engine=str(payload.get("storage_engine", "opfs")),
            next_cursor=next_cursor,
            mutations=merged_state,
        )

        payload["next_cursor"] = next_cursor
        payload["queued_mutations"] = merged_state
        payload["merged_state"] = merged_state
        payload["conflicts_resolved"] = total_conflicts
        payload["queued_mutations_count"] = len(merged_state)
        payload["pwa_sla_met"] = pwa_sla_met
        payload["cursor_digest_sha256"] = cursor_digest

        next_status: str = (
            request.status_override
            if request.status_override is not None
            else ("synced" if pwa_sla_met else "reconciling")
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

    async def delete_sync(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"PWA sync run '{run_id}' not found.")
        payload: dict[str, Any] = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "sync.cursor_advanced",
                {
                    "run_id": record.id,
                    "device_id": payload.get("device_id"),
                    "storage_engine": payload.get("storage_engine"),
                    "next_cursor": payload.get("next_cursor"),
                    "queued_mutations_count": payload.get("queued_mutations_count"),
                    "conflicts_resolved": payload.get("conflicts_resolved", 0),
                    "cursor_digest_sha256": payload.get("cursor_digest_sha256"),
                },
            ),
            (
                "push.sla_evaluated",
                {
                    "run_id": record.id,
                    "lighthouse_score": payload.get("lighthouse_score"),
                    "pwa_sla_met": payload.get("pwa_sla_met"),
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


_SERVICE_INSTANCE: Optional[PwaSyncService] = None


def get_pwa_sync_service() -> PwaSyncService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = PwaSyncService()
    return _SERVICE_INSTANCE


def reset_pwa_sync_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
