"""Execution service for R41-F45 (Visual Bounding-Box PDF & Slide Citation Grounding)."""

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
from research.bbox_citations.visual_bounding_box_pdf_slide_citation_grounding_adapter import (
    BboxCitationRepository,
    compute_accuracy_sla_met,
    compute_span_binding_digest,
    validate_bbox_anchors,
)
from research.bbox_citations.visual_bounding_box_pdf_slide_citation_grounding_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    BboxAnchor,
    BboxCitationCreateRequest,
    BboxCitationListResponse,
    BboxCitationRunResponse,
    BboxCitationUpdateRequest,
)


class BboxCitationService:
    """Tenant-isolated visual bounding-box PDF & slide citation grounding service."""

    def __init__(self, repository: Optional[BboxCitationRepository] = None) -> None:
        self.repository = repository or BboxCitationRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> BboxCitationRunResponse:
        p = json.loads(record.payload_json)
        raw_anchors = p.get("anchors", [])
        anchors = [BboxAnchor.model_validate(item) for item in raw_anchors]
        return BboxCitationRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            source_id=str(p.get("source_id", "")),
            claim_text=str(p.get("claim_text", "")),
            anchors=anchors,
            jump_accuracy_pct=float(p.get("jump_accuracy_pct", 0.0)),
            accuracy_sla_met=bool(p.get("accuracy_sla_met", False)),
            span_binding_sha256=str(p.get("span_binding_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_citation(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: BboxCitationCreateRequest,
    ) -> tuple[BboxCitationRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)
        validate_bbox_anchors(request.anchors)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier citation."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        serialized_anchors = [anchor.model_dump() for anchor in request.anchors]
        accuracy_sla_met = compute_accuracy_sla_met(
            jump_accuracy_pct=request.jump_accuracy_pct
        )
        span_binding_sha256 = compute_span_binding_digest(
            tenant_id=tenant_id,
            source_id=request.source_id,
            claim_text=request.claim_text,
            anchors=serialized_anchors,
        )
        status: str = "grounded" if accuracy_sla_met else "needs_review"
        run_id = f"f45-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "source_id": request.source_id,
            "claim_text": request.claim_text,
            "anchors": serialized_anchors,
            "jump_accuracy_pct": request.jump_accuracy_pct,
            "accuracy_sla_met": accuracy_sla_met,
            "span_binding_sha256": span_binding_sha256,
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
            units=max(1, len(request.anchors)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_citations(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> BboxCitationListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return BboxCitationListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_citation(
        self, *, tenant_id: str, run_id: str
    ) -> BboxCitationRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Bbox citation '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_citation(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: BboxCitationUpdateRequest,
    ) -> BboxCitationRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Bbox citation '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.jump_accuracy_pct is not None:
            payload["jump_accuracy_pct"] = request.jump_accuracy_pct

        accuracy_sla_met = compute_accuracy_sla_met(
            jump_accuracy_pct=float(payload.get("jump_accuracy_pct", 0.0))
        )
        payload["accuracy_sla_met"] = accuracy_sla_met

        next_status: str = (
            request.status_override
            if request.status_override is not None
            else ("grounded" if accuracy_sla_met else "needs_review")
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

    async def delete_citation(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Bbox citation '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        anchors = payload.get("anchors", [])
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "anchors.validated",
                {
                    "run_id": record.id,
                    "source_id": payload.get("source_id"),
                    "anchor_count": len(anchors),
                    "span_binding_sha256": payload.get("span_binding_sha256"),
                },
            ),
            (
                "grounding.evaluated",
                {
                    "run_id": record.id,
                    "jump_accuracy_pct": payload.get("jump_accuracy_pct"),
                    "accuracy_sla_met": payload.get("accuracy_sla_met"),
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


_SERVICE_INSTANCE: Optional[BboxCitationService] = None


def get_bbox_citation_service() -> BboxCitationService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = BboxCitationService()
    return _SERVICE_INSTANCE


def reset_bbox_citation_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
