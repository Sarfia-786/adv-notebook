"""Execution service for R41-F47 (Automated Contradiction, Consensus & Bias Matrix)."""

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
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError
from research.contradiction_matrix.automated_contradiction_consensus_bias_matrix_adapter import (
    ContradictionMatrixRepository,
    summarize_claim_matrix,
)
from research.contradiction_matrix.automated_contradiction_consensus_bias_matrix_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    ContradictionMatrixCreateRequest,
    ContradictionMatrixListResponse,
    ContradictionMatrixRunResponse,
    ContradictionMatrixUpdateRequest,
)


class ContradictionMatrixService:
    """Tenant-isolated NLI claim contradiction, consensus & bias matrix service."""

    def __init__(
        self, repository: Optional[ContradictionMatrixRepository] = None
    ) -> None:
        self.repository = repository or ContradictionMatrixRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> ContradictionMatrixRunResponse:
        p = json.loads(record.payload_json)
        recall = float(p.get("conflict_recall_pct", 0.0))
        return ContradictionMatrixRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            topic=str(p.get("topic", "")),
            supporting_count=int(p.get("supporting_count", 0)),
            contradicting_count=int(p.get("contradicting_count", 0)),
            neutral_count=int(p.get("neutral_count", 0)),
            distinct_sources=int(p.get("distinct_sources", 0)),
            conflict_detected=bool(p.get("conflict_detected", False)),
            conflict_recall_pct=recall,
            recall_sla_met=recall >= 88.0,
            matrix_sha256=str(p.get("matrix_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_matrix(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: ContradictionMatrixCreateRequest,
    ) -> tuple[ContradictionMatrixRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        summary = summarize_claim_matrix(
            tenant_id=tenant_id, topic=request.topic, claims=request.claims
        )
        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier contradiction matrix."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        run_id = f"f47-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "topic": request.topic,
            "conflict_recall_pct": request.conflict_recall_pct,
            "claims": [c.model_dump() for c in request.claims],
            **summary,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="analyzed",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="analyzed",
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
            units=len(request.claims),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_matrices(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> ContradictionMatrixListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return ContradictionMatrixListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_matrix(
        self, *, tenant_id: str, run_id: str
    ) -> ContradictionMatrixRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Contradiction matrix '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_matrix(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: ContradictionMatrixUpdateRequest,
    ) -> ContradictionMatrixRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Contradiction matrix '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.conflict_recall_pct is not None:
            payload["conflict_recall_pct"] = request.conflict_recall_pct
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

    async def delete_matrix(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Contradiction matrix '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "matrix.claims_compared",
                {
                    "run_id": record.id,
                    "conflict_detected": payload.get("conflict_detected"),
                    "distinct_sources": payload.get("distinct_sources"),
                },
            ),
            (
                "matrix.completed",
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


_SERVICE_INSTANCE: Optional[ContradictionMatrixService] = None


def get_contradiction_matrix_service() -> ContradictionMatrixService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = ContradictionMatrixService()
    return _SERVICE_INSTANCE


def reset_contradiction_matrix_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
