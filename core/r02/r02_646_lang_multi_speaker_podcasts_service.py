"""Execution service for R41-F02 (R02 646-Lang Multi-Speaker Podcasts)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from core.prod_kernel import (
    GENESIS_CHECKSUM,
    SCHEMA_VERSION,
    CloudEventEnvelope,
    PersistedFeatureRecord,
    canonical_json,
    compute_audit_checksum,
    sha256_hex,
    utc_now_iso,
)
from core.r02.r02_646_lang_multi_speaker_podcasts_adapter import (
    PodcastV2Repository,
    compile_multi_speaker_ssml,
    compute_streaming_plan,
    validate_bcp47_language,
)
from core.r02.r02_646_lang_multi_speaker_podcasts_schema import (
    CANONICAL_ROUTE,
    EVENT_TYPE,
    FEATURE_ID,
    PodcastCompileRequest,
    PodcastCompileResponse,
    PodcastV2CreateRequest,
    PodcastV2ListResponse,
    PodcastV2RunResponse,
    PodcastV2UpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class PodcastV2Service:
    """Tenant-isolated 646-language multi-speaker podcast orchestration service."""

    def __init__(self, repository: Optional[PodcastV2Repository] = None) -> None:
        self.repository = repository or PodcastV2Repository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> PodcastV2RunResponse:
        payload = json.loads(record.payload_json)
        return PodcastV2RunResponse(
            schema_version=SCHEMA_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            episode_title=str(payload.get("episode_title", "")),
            source_ids=list(payload.get("source_ids", [])),
            target_language=str(payload.get("target_language", "en")),
            speaker_count=int(payload.get("speaker_count", 0)),
            stream_chunk_count=int(payload.get("stream_chunk_count", 0)),
            adaptive_worker_cap=int(payload.get("adaptive_worker_cap", 1)),
            deterministic_cache_key=str(payload.get("deterministic_cache_key", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_episode(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: PodcastV2CreateRequest,
    ) -> tuple[PodcastV2RunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier podcast payload."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        chunk_count, worker_cap, cache_key = compute_streaming_plan(
            episode_title=request.episode_title,
            source_ids=request.source_ids,
            target_language=request.target_language,
            speakers=request.speakers,
            chunk_size_bytes=request.chunk_size_bytes,
            max_worker_concurrency=request.max_worker_concurrency,
        )
        run_id = f"r02-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "episode_title": request.episode_title,
            "source_ids": request.source_ids,
            "target_language": request.target_language,
            "speaker_count": len(request.speakers),
            "speakers": [s.model_dump() for s in request.speakers],
            "stream_chunk_count": chunk_count,
            "adaptive_worker_cap": worker_cap,
            "deterministic_cache_key": cache_key,
            "metadata": request.metadata,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="completed",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="completed",
            payload_json=payload_json,
            audit_checksum=checksum,
            version=1,
            created_at=now,
            updated_at=now,
        )
        saved = await self.repository.create(record)
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=saved.id,
            units=max(1, chunk_count),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                saved, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def get_episode(self, *, tenant_id: str, run_id: str) -> PodcastV2RunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Podcast V2 run '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def compile_podcast_ssml(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PodcastCompileRequest,
    ) -> PodcastCompileResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Podcast V2 run '{run_id}' not found.")
        compiled = compile_multi_speaker_ssml(
            request.script_turns,
            speaking_rate=request.speaking_rate,
        )
        return PodcastCompileResponse(
            schema_version=SCHEMA_VERSION,
            run_id=record.id,
            tenant_id=record.tenant_id,
            compiled_ssml=str(compiled["compiled_ssml"]),
            turn_count=int(compiled["turn_count"]),
            total_words=int(compiled["total_words"]),
            estimated_duration_seconds=float(compiled["estimated_duration_seconds"]),
            audio_cache_sha256=str(compiled["audio_cache_sha256"]),
            languages_detected=list(compiled["languages_detected"]),
        )

    async def list_episodes(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> PodcastV2ListResponse:
        t0 = time.perf_counter()
        records = await self.repository.list_by_tenant(
            tenant_id,
            limit=min(max(limit, 1), 200),
            offset=max(offset, 0),
            status=status,
        )
        total_count = await self.repository.count_by_tenant(tenant_id, status=status)
        elapsed = (time.perf_counter() - t0) * 1000.0
        items = [self._to_response(r, latency_ms=elapsed) for r in records]
        return PodcastV2ListResponse(
            schema_version=SCHEMA_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_episode(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PodcastV2UpdateRequest,
    ) -> PodcastV2RunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Podcast V2 run '{run_id}' not found.")
        payload = json.loads(existing.payload_json)
        if request.target_language is not None:
            payload["target_language"] = validate_bcp47_language(
                request.target_language
            )
        if request.max_worker_concurrency is not None:
            payload["adaptive_worker_cap"] = min(
                request.max_worker_concurrency,
                max(1, int(payload.get("stream_chunk_count", 1))),
            )
        next_status = request.status_override or existing.status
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

    async def delete_episode(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": SCHEMA_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_episode(tenant_id=tenant_id, run_id=run_id)
        stages = [
            (
                "pipeline.scheduled",
                {
                    "target_language": run.target_language,
                    "adaptive_worker_cap": run.adaptive_worker_cap,
                },
            ),
            (
                "chunks.verified",
                {
                    "stream_chunk_count": run.stream_chunk_count,
                    "deterministic_cache_key": run.deterministic_cache_key,
                },
            ),
            (
                "episode.ready",
                {
                    "status": run.status,
                    "version": run.version,
                    "audit_checksum": run.audit_checksum,
                },
            ),
        ]
        for stage, details in stages:
            env = CloudEventEnvelope(
                source=CANONICAL_ROUTE,
                type=EVENT_TYPE,
                subject=run.id,
                data={"stage": stage, "tenant_id": tenant_id, **details},
            )
            yield env.to_sse_frame()

    def health_status(self, tenant_id: str) -> dict[str, Any]:
        breaker = self.repository.breaker_for(tenant_id)
        degraded = tenant_id in self.repository.degraded_tenants
        return {
            "feature_id": FEATURE_ID,
            "schema_version": SCHEMA_VERSION,
            "status": "degraded" if degraded else "healthy",
            "circuit_state": breaker.state.value,
            "failure_count": breaker.failure_count,
            "otel_buffered_spans": self.repository.otel_buffer.count,
        }


_DEFAULT_SERVICE: Optional[PodcastV2Service] = None


def get_podcast_v2_service() -> PodcastV2Service:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = PodcastV2Service()
    return _DEFAULT_SERVICE
