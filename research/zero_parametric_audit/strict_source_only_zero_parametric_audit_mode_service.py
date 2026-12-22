"""Execution service for R41-F48 (Strict "Source-Only Zero-Parametric" Audit Mode)."""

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
    validate_status_transition,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError
from research.zero_parametric_audit.strict_source_only_zero_parametric_audit_mode_adapter import (
    ZeroParametricAuditRepository,
    evaluate_zero_parametric_audit,
)
from research.zero_parametric_audit.strict_source_only_zero_parametric_audit_mode_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    ZeroParametricAuditCreateRequest,
    ZeroParametricAuditListResponse,
    ZeroParametricAuditRunResponse,
    ZeroParametricAuditUpdateRequest,
)

_FORBIDDEN_AUDIT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "flagged": ("verified",),
}


class ZeroParametricAuditService:
    """Tenant-isolated strict source-only zero-parametric audit enforcement service."""

    def __init__(
        self, repository: Optional[ZeroParametricAuditRepository] = None
    ) -> None:
        self.repository = repository or ZeroParametricAuditRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> ZeroParametricAuditRunResponse:
        p = json.loads(record.payload_json)
        ungrounded_rate_pct = float(p.get("ungrounded_rate_pct", 0.0))
        return ZeroParametricAuditRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            brief_id=str(p.get("brief_id", "")),
            strict_lock=bool(p.get("strict_lock", True)),
            sentence_count=int(p.get("sentence_count", 0)),
            grounded_count=int(p.get("grounded_count", 0)),
            abstained_count=int(p.get("abstained_count", 0)),
            ungrounded_rate_pct=ungrounded_rate_pct,
            hallucination_sla_met=bool(
                p.get("hallucination_sla_met", ungrounded_rate_pct < 0.3)
            ),
            audit_trail_sha256=str(p.get("audit_trail_sha256", "")),
            flagged_sentence_ids=[str(x) for x in p.get("flagged_sentence_ids", [])],
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_audit(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: ZeroParametricAuditCreateRequest,
    ) -> tuple[ZeroParametricAuditRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier zero-parametric audit."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        (
            grounded_count,
            abstained_count,
            ungrounded_rate_pct,
            hallucination_sla_met,
            audit_trail_sha256,
            flagged_ids,
        ) = evaluate_zero_parametric_audit(
            tenant_id=tenant_id,
            brief_id=request.brief_id,
            strict_lock=request.strict_lock,
            sentences=request.sentences,
            source_chunks=request.source_chunks or None,
        )

        sentence_count = len(request.sentences)
        if abstained_count == sentence_count:
            initial_status = "abstained"
        elif ungrounded_rate_pct > 0.0:
            initial_status = "flagged"
        else:
            initial_status = "verified"

        run_id = f"f48-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "brief_id": request.brief_id,
            "strict_lock": request.strict_lock,
            "sentence_count": sentence_count,
            "grounded_count": grounded_count,
            "abstained_count": abstained_count,
            "ungrounded_rate_pct": ungrounded_rate_pct,
            "hallucination_sla_met": hallucination_sla_met,
            "audit_trail_sha256": audit_trail_sha256,
            "flagged_sentence_ids": flagged_ids,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=initial_status,
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status=initial_status,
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
            units=max(1, sentence_count),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_audits(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> ZeroParametricAuditListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return ZeroParametricAuditListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_audit(
        self, *, tenant_id: str, run_id: str
    ) -> ZeroParametricAuditRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Zero-parametric audit '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_audit(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: ZeroParametricAuditUpdateRequest,
    ) -> ZeroParametricAuditRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Zero-parametric audit '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        if request.status_override is not None:
            next_status = validate_status_transition(
                existing.status,
                request.status_override,
                forbidden_transitions=_FORBIDDEN_AUDIT_TRANSITIONS,
            )
        else:
            next_status = existing.status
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

    async def delete_audit(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Zero-parametric audit '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "audit.grounding_checked",
                {
                    "run_id": record.id,
                    "brief_id": payload.get("brief_id"),
                    "grounded_count": payload.get("grounded_count"),
                    "abstained_count": payload.get("abstained_count"),
                    "ungrounded_rate_pct": payload.get("ungrounded_rate_pct"),
                },
            ),
            (
                "audit.completed",
                {
                    "run_id": record.id,
                    "status": record.status,
                    "hallucination_sla_met": payload.get("hallucination_sla_met"),
                    "audit_trail_sha256": payload.get("audit_trail_sha256"),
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


_SERVICE_INSTANCE: Optional[ZeroParametricAuditService] = None


def get_zero_parametric_audit_service() -> ZeroParametricAuditService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = ZeroParametricAuditService()
    return _SERVICE_INSTANCE


def reset_zero_parametric_audit_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
