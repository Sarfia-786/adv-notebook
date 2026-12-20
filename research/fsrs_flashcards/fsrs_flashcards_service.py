"""Execution service for R41-F60 (Spaced-Repetition Flashcards & R42 DeepTutor Escalation)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from core.prod_kernel import (
    GENESIS_CHECKSUM,
    CloudEventEnvelope,
    OtelSpanRingBuffer,
    PersistedFeatureRecord,
    canonical_json,
    compute_audit_checksum,
    sha256_hex,
    utc_now_iso,
    validate_status_transition,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError
from research.fsrs_flashcards.fsrs_flashcards_adapter import (
    FsrsFlashcardRepository,
    schedule_fsrs_review,
)
from research.fsrs_flashcards.fsrs_flashcards_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    FlashcardCreateRequest,
    FlashcardListResponse,
    FlashcardRunResponse,
    FlashcardUpdateRequest,
    FsrsReviewRequest,
    FsrsReviewResponse,
)


class FsrsFlashcardsService:
    """Tenant-isolated spaced-repetition flashcard deck & DeepTutor escalation service."""

    def __init__(self, repository: Optional[FsrsFlashcardRepository] = None) -> None:
        self.repository = repository or FsrsFlashcardRepository()
        self.otel_buffer: OtelSpanRingBuffer = self.repository.otel_buffer

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> FlashcardRunResponse:
        p = json.loads(record.payload_json)
        return FlashcardRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            deck_title=str(p.get("deck_title", "")),
            subject_id=str(p.get("subject_id", "default")),
            card_count=int(p.get("card_count", 1)),
            desired_retention=float(p.get("desired_retention", 0.9)),
            lapse_threshold=int(p.get("lapse_threshold", 3)),
            review_count=int(p.get("review_count", 0)),
            escalated_card_count=int(p.get("escalated_card_count", 0)),
            tags=[str(t) for t in p.get("tags", [])],
            metadata=dict(p.get("metadata", {})),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_deck(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: FlashcardCreateRequest,
    ) -> tuple[FlashcardRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier flashcard deck."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        run_id = f"f60-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "deck_title": request.deck_title,
            "subject_id": request.subject_id,
            "card_count": request.card_count,
            "desired_retention": request.desired_retention,
            "lapse_threshold": request.lapse_threshold,
            "review_count": 0,
            "escalated_card_count": 0,
            "tags": list(request.tags),
            "metadata": dict(request.metadata),
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="active",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="active",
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
            units=max(1, request.card_count),
            idempotency_key=clean_key,
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.otel_buffer.emit(
            "r41_f60.create_deck",
            attributes={
                "feature_id": FEATURE_ID,
                "tenant_id": tenant_id,
                "run_id": run_id,
                "card_count": request.card_count,
                "latency_ms": round(latency_ms, 3),
            },
            duration_ms=latency_ms,
        )
        return self._to_response(record, replayed=False, latency_ms=latency_ms), False

    async def get_deck(self, *, tenant_id: str, run_id: str) -> FlashcardRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Flashcard deck '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_decks(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> FlashcardListResponse:
        t0 = time.perf_counter()
        records = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        elapsed = (time.perf_counter() - t0) * 1000.0
        return FlashcardListResponse(
            items=[self._to_response(r, latency_ms=elapsed) for r in records],
            total=total,
            limit=limit,
            offset=offset,
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def update_deck(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: FlashcardUpdateRequest,
    ) -> FlashcardRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Flashcard deck '{run_id}' not found.")
        if existing.version != request.expected_version:
            raise ConflictError(
                f"Optimistic lock mismatch: expected version {request.expected_version}, found {existing.version}."
            )
        p = json.loads(existing.payload_json)
        if request.deck_title is not None:
            p["deck_title"] = request.deck_title
        if request.card_count is not None:
            p["card_count"] = request.card_count
        if request.desired_retention is not None:
            p["desired_retention"] = request.desired_retention
        if request.lapse_threshold is not None:
            p["lapse_threshold"] = request.lapse_threshold
        if request.tags is not None:
            p["tags"] = list(request.tags)

        next_status = request.status_override or existing.status
        validated_status = validate_status_transition(existing.status, next_status)
        new_version = existing.version + 1
        new_payload_json = canonical_json(p)
        new_checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=validated_status,
            version=new_version,
            payload_json=new_payload_json,
            previous_checksum=existing.audit_checksum,
        )
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=validated_status,
            payload_json=new_payload_json,
            audit_checksum=new_checksum,
        )
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def delete_deck(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        t0 = time.perf_counter()
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Flashcard deck '{run_id}' not found.")
        return {
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_ledger_refunded": False,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }

    async def review_card(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: FsrsReviewRequest,
    ) -> FsrsReviewResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Flashcard deck '{run_id}' not found.")

        scheduled = schedule_fsrs_review(
            run_id=run_id,
            tenant_id=tenant_id,
            card_id=request.card_id,
            rating=request.rating,
            elapsed_days=request.elapsed_days,
            stability=request.stability,
            difficulty=request.difficulty,
            lapses=request.lapses,
            lapse_threshold=request.lapse_threshold,
            desired_retention=request.desired_retention,
        )

        p = json.loads(existing.payload_json)
        p["review_count"] = int(p.get("review_count", 0)) + 1
        if scheduled["escalate_to_deeptutor"]:
            p["escalated_card_count"] = int(p.get("escalated_card_count", 0)) + 1
        p["last_schedule_sha256"] = scheduled["schedule_sha256"]

        next_status = (
            "escalated" if scheduled["escalate_to_deeptutor"] else existing.status
        )
        validated_status = validate_status_transition(existing.status, next_status)
        new_version = existing.version + 1
        new_payload_json = canonical_json(p)
        new_checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=validated_status,
            version=new_version,
            payload_json=new_payload_json,
            previous_checksum=existing.audit_checksum,
        )
        await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=existing.version,
            status=validated_status,
            payload_json=new_payload_json,
            audit_checksum=new_checksum,
        )

        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.otel_buffer.emit(
            "r41_f60.review_card",
            attributes={
                "feature_id": FEATURE_ID,
                "tenant_id": tenant_id,
                "run_id": run_id,
                "card_id": request.card_id,
                "rating": request.rating,
                "escalate_to_deeptutor": scheduled["escalate_to_deeptutor"],
                "latency_ms": round(latency_ms, 3),
            },
            duration_ms=latency_ms,
        )
        return FsrsReviewResponse(
            schema_version=CONTRACT_VERSION,
            latency_ms=round(latency_ms, 3),
            **scheduled,
        )

    async def health_status(self, tenant_id: str) -> dict[str, Any]:
        return await self.repository.probe_healthz(tenant_id)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Flashcard deck '{run_id}' not found.")
        resp = self._to_response(record)
        for stage in ("initialized", "scheduled", resp.status):
            env = CloudEventEnvelope(
                type=EVENT_TYPE,
                source=CANONICAL_ROUTE,
                subject=run_id,
                data={
                    "stage": stage,
                    "run_id": run_id,
                    "review_count": resp.review_count,
                    "escalated_card_count": resp.escalated_card_count,
                    "audit_checksum": resp.audit_checksum,
                },
            )
            yield env.to_sse_frame()


_service_singleton: Optional[FsrsFlashcardsService] = None


def get_fsrs_flashcards_service() -> FsrsFlashcardsService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = FsrsFlashcardsService()
    return _service_singleton
