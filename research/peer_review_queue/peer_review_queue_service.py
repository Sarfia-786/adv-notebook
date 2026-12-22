"""Service orchestration for R41-F66: Annotated Team Peer-Review & Fact-Check Sign-Off Queue."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, AsyncIterator, Optional

from core.prod_kernel import (
    CloudEventEnvelope,
    OtelSpanRingBuffer,
    PersistedFeatureRecord,
    sha256_hex,
    utc_now_iso,
    validate_status_transition,
)
from open_notebook.exceptions import ConflictError, NotFoundError
from research.peer_review_queue.peer_review_queue_adapter import (
    PeerReviewQueueRepository,
    evaluate_peer_review_signoff,
)
from research.peer_review_queue.peer_review_queue_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    PeerReviewCreateRequest,
    PeerReviewListResponse,
    PeerReviewRunResponse,
    PeerReviewSignOffRequest,
    PeerReviewSignOffResponse,
    PeerReviewUpdateRequest,
)


class PeerReviewQueueService:
    """Orchestrates CRUD, claim sign-off evaluation, SSE streaming, and health for R41-F66."""

    def __init__(self, repository: Optional[PeerReviewQueueRepository] = None) -> None:
        self.repository = repository or PeerReviewQueueRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> PeerReviewRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return PeerReviewRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            title=str(data.get("title", "")),
            reviewer_id=str(data.get("reviewer_id", "")),
            total_claims=int(data.get("total_claims", 0)),
            verified_claims=int(data.get("verified_claims", 0)),
            unverified_high_risk_ids=list(data.get("unverified_high_risk_ids", [])),
            parallel_sections_cleared=list(data.get("parallel_sections_cleared", [])),
            ready_to_publish=bool(data.get("ready_to_publish", False)),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_review(
        self,
        *,
        tenant_id: str,
        request: PeerReviewCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> PeerReviewRunResponse:
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)
        idem = (idempotency_key or "").strip() or f"idem-{uuid.uuid4().hex}"
        fp = sha256_hex(json.dumps(request.model_dump(mode="json"), sort_keys=True))

        existing = await self.repository.get_by_idempotency_key(tenant_id, idem)
        if existing is not None:
            if existing.request_fingerprint != fp:
                raise ConflictError(
                    "Idempotency-Key already used with a different payload."
                )
            dt = (time.perf_counter() - t0) * 1000.0
            return self._to_response(
                existing,
                replayed=True,
                degraded=tenant_id in self.repository.degraded_tenants,
                latency_ms=dt,
            )

        run_id = f"prq-{uuid.uuid4().hex[:12]}"
        evaluated = evaluate_peer_review_signoff(
            run_id=run_id,
            tenant_id=tenant_id,
            reviewer_id=request.reviewer_id,
            claims=request.claims,
        )
        payload = {
            "title": request.title,
            "reviewer_id": request.reviewer_id,
            "total_claims": evaluated["total_claims"],
            "verified_claims": evaluated["verified_claims"],
            "unverified_high_risk_ids": evaluated["unverified_high_risk_ids"],
            "parallel_sections_cleared": evaluated["parallel_sections_cleared"],
            "ready_to_publish": evaluated["ready_to_publish"],
        }
        payload_json = json.dumps(payload, sort_keys=True)
        now = utc_now_iso()
        rec = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=idem,
            request_fingerprint=fp,
            status="active",
            version=1,
            payload_json=payload_json,
            audit_checksum=evaluated["reviewer_receipt_sha256"],
            created_at=now,
            updated_at=now,
            deleted_at=None,
        )
        await self.repository.create(rec)
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=run_id,
            units=1,
            idempotency_key=idem,
        )
        dt = (time.perf_counter() - t0) * 1000.0
        self.spans.emit("r41_f66.create_review", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_reviews(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> PeerReviewListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return PeerReviewListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_review(self, *, tenant_id: str, run_id: str) -> PeerReviewRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Peer review run '{run_id}' not found.")
        return self._to_response(rec)

    async def update_review(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PeerReviewUpdateRequest,
    ) -> PeerReviewRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Peer review run '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.title is not None:
            payload["title"] = request.title
        payload_json = json.dumps(payload, sort_keys=True)
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=next_status,
            payload_json=payload_json,
            audit_checksum=sha256_hex(payload_json),
        )
        return self._to_response(updated)

    async def delete_review(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Peer review run '{run_id}' not found.")
        return True

    async def sign_off(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PeerReviewSignOffRequest,
    ) -> PeerReviewSignOffResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Peer review run '{run_id}' not found.")
        result = evaluate_peer_review_signoff(
            run_id=run_id,
            tenant_id=tenant_id,
            reviewer_id=request.reviewer_id,
            claims=request.claims,
        )
        return PeerReviewSignOffResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Peer review run '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.peer_review_queue.updated",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[PeerReviewQueueService] = None


def get_peer_review_queue_service() -> PeerReviewQueueService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = PeerReviewQueueService()
    return _service_singleton
