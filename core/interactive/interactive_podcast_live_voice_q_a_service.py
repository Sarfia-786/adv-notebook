"""Production service for R41-F03: Interactive Podcast Live Voice Q&A."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from core.interactive.interactive_podcast_live_voice_q_a_adapter import (
    VoiceQARepository,
    merge_vector_clocks,
    reconcile_deltas,
)
from core.interactive.interactive_podcast_live_voice_q_a_schema import (
    CANONICAL_ROUTE,
    EVENT_TYPE,
    FEATURE_ID,
    VoiceQACreateRequest,
    VoiceQAListResponse,
    VoiceQARunResponse,
    VoiceQAUpdateRequest,
)
from core.prod_kernel import (
    GENESIS_CHECKSUM,
    SCHEMA_VERSION,
    CircuitState,
    CloudEventEnvelope,
    PersistedFeatureRecord,
    canonical_json,
    compute_audit_checksum,
    sha256_hex,
    utc_now_iso,
)
from open_notebook.exceptions import ConflictError, NotFoundError


class VoiceQAService:
    """Service layer orchestrating R41-F03 live voice Q&A sessions."""

    def __init__(self, repository: Optional[VoiceQARepository] = None) -> None:
        self.repository: VoiceQARepository = repository or VoiceQARepository()

    def _record_to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool,
        latency_ms: float,
    ) -> VoiceQARunResponse:
        payload: dict[str, Any] = json.loads(record.payload_json)
        return VoiceQARunResponse(
            schema_version=SCHEMA_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            podcast_episode_id=str(payload.get("podcast_episode_id", "")),
            locale=str(payload.get("locale", "en-US")),
            lamport_clock=int(payload.get("lamport_clock", 0)),
            vector_clock={
                str(k): int(v) for k, v in dict(payload.get("vector_clock", {})).items()
            },
            merged_turns=list(payload.get("merged_turns", [])),
            compacted_turn_count=int(payload.get("compacted_turn_count", 0)),
            snapshot_digest=str(payload.get("snapshot_digest", GENESIS_CHECKSUM)),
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
        request: VoiceQACreateRequest,
    ) -> tuple[VoiceQARunResponse, bool]:
        """Create a new voice Q&A session with idempotency replay and usage metering."""
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id)

        request_fingerprint = sha256_hex(
            canonical_json(request.model_dump(mode="json"))
        )
        existing = await self.repository.get_by_idempotency_key(
            tenant_id, idempotency_key
        )
        if existing is not None:
            if existing.request_fingerprint != request_fingerprint:
                raise ConflictError(
                    f"Idempotency key '{idempotency_key}' was already used with a "
                    "different request payload."
                )
            latency_ms = (time.perf_counter() - t0) * 1000.0
            self.repository.otel_buffer.emit(
                "r41.f03.create_session.replay",
                {"tenant_id": tenant_id, "run_id": existing.id},
                duration_ms=latency_ms,
            )
            return (
                self._record_to_response(
                    existing, replayed=True, latency_ms=latency_ms
                ),
                True,
            )

        (
            merged_turns,
            lamport_clock,
            vector_clock,
            compacted_count,
            snapshot_digest,
        ) = reconcile_deltas(
            [],
            request.initial_turns,
            request.compaction_threshold,
        )

        run_id = f"vqa-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        status = "active"
        payload_dict: dict[str, Any] = {
            "podcast_episode_id": request.podcast_episode_id,
            "locale": request.locale,
            "compaction_threshold": request.compaction_threshold,
            "metadata": request.metadata,
            "lamport_clock": lamport_clock,
            "vector_clock": vector_clock,
            "merged_turns": merged_turns,
            "compacted_turn_count": compacted_count,
            "snapshot_digest": snapshot_digest,
        }
        payload_json = canonical_json(payload_dict)
        audit_checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=status,
            version=1,
            payload_json=payload_json,
        )

        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=idempotency_key,
            request_fingerprint=request_fingerprint,
            status=status,
            payload_json=payload_json,
            audit_checksum=audit_checksum,
            version=1,
            deleted_at=None,
            created_at=now,
            updated_at=now,
        )
        persisted = await self.repository.create(record)
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=persisted.id,
            units=max(1, len(request.initial_turns)),
            idempotency_key=idempotency_key,
        )

        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repository.otel_buffer.emit(
            "r41.f03.create_session",
            {
                "tenant_id": tenant_id,
                "run_id": persisted.id,
                "turn_count": len(merged_turns),
            },
            duration_ms=latency_ms,
        )
        return (
            self._record_to_response(persisted, replayed=False, latency_ms=latency_ms),
            False,
        )

    async def get_session(self, *, tenant_id: str, run_id: str) -> VoiceQARunResponse:
        """Fetch an active voice Q&A session by ID for the given tenant."""
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id)
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Voice Q&A session '{run_id}' not found.")
        latency_ms = (time.perf_counter() - t0) * 1000.0
        return self._record_to_response(record, replayed=False, latency_ms=latency_ms)

    async def list_sessions(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> VoiceQAListResponse:
        """List active voice Q&A sessions for a tenant."""
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id)
        records = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total_count = await self.repository.count_by_tenant(tenant_id, status=status)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        items = [
            self._record_to_response(r, replayed=False, latency_ms=latency_ms)
            for r in records
        ]
        return VoiceQAListResponse(
            schema_version=SCHEMA_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def apply_delta(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: VoiceQAUpdateRequest,
    ) -> VoiceQARunResponse:
        """Reconcile incoming voice turn deltas under optimistic version locking."""
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id)

        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Voice Q&A session '{run_id}' not found.")
        if existing.version != request.expected_version:
            raise ConflictError(
                f"Optimistic lock conflict on '{run_id}': "
                f"expected version {request.expected_version}, found {existing.version}."
            )

        existing_payload: dict[str, Any] = json.loads(existing.payload_json)
        existing_turns: list[dict[str, Any]] = list(
            existing_payload.get("merged_turns", [])
        )
        compaction_threshold = int(existing_payload.get("compaction_threshold", 32))
        prior_compacted_count = int(existing_payload.get("compacted_turn_count", 0))
        prior_snapshot_digest = str(
            existing_payload.get("snapshot_digest", GENESIS_CHECKSUM)
        )
        prior_vector_clock: dict[str, int] = {
            str(k): int(v)
            for k, v in dict(existing_payload.get("vector_clock", {})).items()
        }
        prior_lamport = int(existing_payload.get("lamport_clock", 0))

        (
            merged_turns,
            reconciled_lamport,
            reconciled_vc,
            compacted_count,
            snapshot_digest,
        ) = reconcile_deltas(
            existing_turns,
            request.delta_turns,
            compaction_threshold,
            prior_compacted_count=prior_compacted_count,
            prior_snapshot_digest=prior_snapshot_digest,
            force_compact=request.compact_snapshot,
        )

        merged_vc = merge_vector_clocks(prior_vector_clock, reconciled_vc)
        lamport_clock = max(reconciled_lamport, prior_lamport + 1)

        updated_payload: dict[str, Any] = {
            "podcast_episode_id": str(existing_payload.get("podcast_episode_id", "")),
            "locale": str(existing_payload.get("locale", "en-US")),
            "compaction_threshold": compaction_threshold,
            "metadata": dict(existing_payload.get("metadata", {})),
            "lamport_clock": lamport_clock,
            "vector_clock": merged_vc,
            "merged_turns": merged_turns,
            "compacted_turn_count": compacted_count,
            "snapshot_digest": snapshot_digest,
        }
        payload_json = canonical_json(updated_payload)
        next_version = existing.version + 1
        audit_checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=existing.status,
            version=next_version,
            payload_json=payload_json,
            previous_checksum=existing.audit_checksum,
        )

        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=existing.status,
            payload_json=payload_json,
            audit_checksum=audit_checksum,
        )

        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repository.otel_buffer.emit(
            "r41.f03.apply_delta",
            {
                "tenant_id": tenant_id,
                "run_id": run_id,
                "version": updated.version,
                "compacted_turn_count": compacted_count,
            },
            duration_ms=latency_ms,
        )
        return self._record_to_response(updated, replayed=False, latency_ms=latency_ms)

    async def delete_session(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        """Soft-delete a voice Q&A session without refunding immutable usage."""
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id)
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repository.otel_buffer.emit(
            "r41.f03.delete_session",
            {"tenant_id": tenant_id, "run_id": run_id},
            duration_ms=latency_ms,
        )
        return {
            "schema_version": SCHEMA_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
            "latency_ms": round(latency_ms, 3),
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        """Yield CloudEvents 1.0 SSE frames for snapshot, delta, and sync stages."""
        session = await self.get_session(tenant_id=tenant_id, run_id=run_id)
        subject = f"{tenant_id}/{run_id}"

        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "snapshot.loaded",
                {
                    "stage": "snapshot.loaded",
                    "run_id": session.id,
                    "tenant_id": session.tenant_id,
                    "version": session.version,
                    "snapshot_digest": session.snapshot_digest,
                    "compacted_turn_count": session.compacted_turn_count,
                    "audit_checksum": session.audit_checksum,
                },
            ),
            (
                "delta.reconciled",
                {
                    "stage": "delta.reconciled",
                    "run_id": session.id,
                    "tenant_id": session.tenant_id,
                    "lamport_clock": session.lamport_clock,
                    "vector_clock": session.vector_clock,
                    "turn_count": len(session.merged_turns),
                    "merged_turns": session.merged_turns,
                },
            ),
            (
                "session.synced",
                {
                    "stage": "session.synced",
                    "run_id": session.id,
                    "tenant_id": session.tenant_id,
                    "podcast_episode_id": session.podcast_episode_id,
                    "locale": session.locale,
                    "status": session.status,
                    "version": session.version,
                    "audit_checksum": session.audit_checksum,
                },
            ),
        ]

        for _, data in stages:
            envelope = CloudEventEnvelope(
                source=CANONICAL_ROUTE,
                type=EVENT_TYPE,
                subject=subject,
                data=data,
            )
            yield envelope.to_sse_frame()

    def health_status(self, tenant_id: str) -> dict[str, Any]:
        """Return per-tenant circuit breaker and health diagnostics."""
        breaker = self.repository.breaker_for(tenant_id)
        is_degraded = (
            tenant_id in self.repository.degraded_tenants
            or breaker.state != CircuitState.CLOSED
        )
        return {
            "schema_version": SCHEMA_VERSION,
            "feature_id": FEATURE_ID,
            "table_name": self.repository.table_name,
            "tenant_id": tenant_id,
            "status": "degraded" if is_degraded else "healthy",
            "degraded": is_degraded,
            "circuit_state": breaker.state.value,
            "failure_count": breaker.failure_count,
            "probe_allowed": breaker.allow_healthz_probe(),
            "otel_buffered_spans": self.repository.otel_buffer.count,
            "timestamp": utc_now_iso(),
        }


_VOICE_QA_SERVICE: Optional[VoiceQAService] = None


def get_voice_qa_service() -> VoiceQAService:
    """Return the process-wide VoiceQAService singleton."""
    global _VOICE_QA_SERVICE
    if _VOICE_QA_SERVICE is None:
        _VOICE_QA_SERVICE = VoiceQAService()
    return _VOICE_QA_SERVICE
