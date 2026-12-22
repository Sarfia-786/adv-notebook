"""Execution service for R41-F50 (Interactive Live-Interruption Podcast Mode)."""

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
from research.interactive_podcast.interactive_live_interruption_podcast_mode_adapter import (
    BARGE_IN_SLA_THRESHOLD_MS,
    InteractivePodcastRepository,
    compute_session_digest,
    process_barge_in_interruption,
)
from research.interactive_podcast.interactive_live_interruption_podcast_mode_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    BargeInRequest,
    BargeInResponse,
    InteractivePodcastCreateRequest,
    InteractivePodcastListResponse,
    InteractivePodcastRunResponse,
    InteractivePodcastUpdateRequest,
)


class InteractivePodcastService:
    """Tenant-isolated interactive live-interruption podcast session manager."""

    def __init__(
        self, repository: Optional[InteractivePodcastRepository] = None
    ) -> None:
        self.repository = repository or InteractivePodcastRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> InteractivePodcastRunResponse:
        p = json.loads(record.payload_json)
        pause_offset_ms = int(p.get("pause_offset_ms", 0))
        barge_in_reply_ms = float(p.get("barge_in_reply_ms", 420.0))
        return InteractivePodcastRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            episode_id=str(p.get("episode_id", "")),
            pause_offset_ms=pause_offset_ms,
            resume_cursor_ms=int(p.get("resume_cursor_ms", pause_offset_ms)),
            listener_question=str(p.get("listener_question", "")),
            aec_enabled=bool(p.get("aec_enabled", True)),
            persist_voice_buffer=bool(p.get("persist_voice_buffer", False)),
            barge_in_reply_ms=barge_in_reply_ms,
            barge_in_sla_met=bool(
                p.get(
                    "barge_in_sla_met",
                    barge_in_reply_ms < BARGE_IN_SLA_THRESHOLD_MS,
                )
            ),
            session_digest_sha256=str(p.get("session_digest_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_session(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: InteractivePodcastCreateRequest,
    ) -> tuple[InteractivePodcastRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        if not request.aec_enabled:
            raise InvalidInputError(
                "aec_enabled must be True to enforce echo-loop protection."
            )
        if request.persist_voice_buffer:
            raise InvalidInputError(
                "persist_voice_buffer must be False to preserve session-only voice buffer privacy."
            )
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier podcast session."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        resume_cursor_ms, barge_in_sla_met, digest_sha = compute_session_digest(
            tenant_id=tenant_id,
            episode_id=request.episode_id,
            pause_offset_ms=request.pause_offset_ms,
            listener_question=request.listener_question,
            aec_enabled=request.aec_enabled,
            persist_voice_buffer=request.persist_voice_buffer,
            barge_in_reply_ms=request.barge_in_reply_ms,
        )
        run_id = f"f50-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "episode_id": request.episode_id,
            "pause_offset_ms": request.pause_offset_ms,
            "resume_cursor_ms": resume_cursor_ms,
            "listener_question": request.listener_question,
            "aec_enabled": request.aec_enabled,
            "persist_voice_buffer": request.persist_voice_buffer,
            "barge_in_reply_ms": request.barge_in_reply_ms,
            "barge_in_sla_met": barge_in_sla_met,
            "session_digest_sha256": digest_sha,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="live_qa",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="live_qa",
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
            units=1,
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record,
                replayed=False,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            ),
            False,
        )

    async def handle_barge_in(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: BargeInRequest,
    ) -> BargeInResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Interactive podcast session '{run_id}' not found.")
        result = process_barge_in_interruption(
            run_id=run_id,
            tenant_id=tenant_id,
            playback_offset_ms=request.playback_offset_ms,
            user_utterance=request.user_utterance,
            aec_confidence=request.aec_confidence,
            aec_threshold=request.aec_threshold,
            ephemeral_audio_bytes=request.ephemeral_audio_bytes,
            prior_turns=request.prior_turns,
        )
        return BargeInResponse(**result)

    async def list_sessions(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> InteractivePodcastListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return InteractivePodcastListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_session(
        self, *, tenant_id: str, run_id: str
    ) -> InteractivePodcastRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Interactive podcast session '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_session(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: InteractivePodcastUpdateRequest,
    ) -> InteractivePodcastRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Interactive podcast session '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.pause_offset_ms is not None:
            payload["pause_offset_ms"] = request.pause_offset_ms

        resume_cursor_ms, barge_in_sla_met, digest_sha = compute_session_digest(
            tenant_id=tenant_id,
            episode_id=str(payload.get("episode_id", "")),
            pause_offset_ms=int(payload.get("pause_offset_ms", 0)),
            listener_question=str(payload.get("listener_question", "")),
            aec_enabled=bool(payload.get("aec_enabled", True)),
            persist_voice_buffer=bool(payload.get("persist_voice_buffer", False)),
            barge_in_reply_ms=float(payload.get("barge_in_reply_ms", 420.0)),
        )
        payload["resume_cursor_ms"] = resume_cursor_ms
        payload["barge_in_sla_met"] = barge_in_sla_met
        payload["session_digest_sha256"] = digest_sha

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

    async def delete_session(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Interactive podcast session '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "podcast.interrupted",
                {
                    "run_id": record.id,
                    "episode_id": payload.get("episode_id"),
                    "pause_offset_ms": payload.get("pause_offset_ms"),
                    "barge_in_sla_met": payload.get("barge_in_sla_met"),
                },
            ),
            (
                "podcast.session_state",
                {
                    "run_id": record.id,
                    "resume_cursor_ms": payload.get("resume_cursor_ms"),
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


_SERVICE_INSTANCE: Optional[InteractivePodcastService] = None


def get_interactive_podcast_service() -> InteractivePodcastService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = InteractivePodcastService()
    return _SERVICE_INSTANCE


def reset_interactive_podcast_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
