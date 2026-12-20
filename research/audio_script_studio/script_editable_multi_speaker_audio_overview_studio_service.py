"""Execution service for R41-F49 (Script-Editable Multi-Speaker Audio Overview Studio)."""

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
from research.audio_script_studio.script_editable_multi_speaker_audio_overview_studio_adapter import (
    AudioScriptStudioRepository,
    compute_audio_cache_sha256,
    validate_distinct_speakers,
)
from research.audio_script_studio.script_editable_multi_speaker_audio_overview_studio_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    AudioScriptCreateRequest,
    AudioScriptListResponse,
    AudioScriptRunResponse,
    AudioScriptUpdateRequest,
    ScriptTurn,
)


class AudioScriptStudioService:
    """Tenant-isolated script-editable multi-speaker audio overview studio service."""

    def __init__(
        self, repository: Optional[AudioScriptStudioRepository] = None
    ) -> None:
        self.repository = repository or AudioScriptStudioRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> AudioScriptRunResponse:
        p = json.loads(record.payload_json)
        raw_turns = p.get("turns", [])
        turns = [ScriptTurn.model_validate(item) for item in raw_turns]
        raw_glossary = p.get("pronunciation_glossary", {})
        glossary = {str(k): str(v) for k, v in raw_glossary.items()}
        estimated_render_sec = float(p.get("estimated_render_sec", 0.0))
        return AudioScriptRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            episode_title=str(p.get("episode_title", "")),
            tts_engine=str(p.get("tts_engine", "kokoro_82m_cpu")),
            turns=turns,
            pronunciation_glossary=glossary,
            speaker_count=int(p.get("speaker_count", 0)),
            estimated_render_sec=estimated_render_sec,
            render_sla_met=bool(p.get("render_sla_met", estimated_render_sec < 20.0)),
            audio_cache_sha256=str(p.get("audio_cache_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_script(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: AudioScriptCreateRequest,
    ) -> tuple[AudioScriptRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        speaker_count = validate_distinct_speakers(request.turns)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier audio script."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        audio_cache_sha = compute_audio_cache_sha256(
            tts_engine=request.tts_engine,
            turns=request.turns,
            pronunciation_glossary=request.pronunciation_glossary,
        )
        render_sla_met = request.estimated_render_sec < 20.0
        run_id = f"f49-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "episode_title": request.episode_title,
            "tts_engine": request.tts_engine,
            "turns": [turn.model_dump() for turn in request.turns],
            "pronunciation_glossary": dict(request.pronunciation_glossary),
            "speaker_count": speaker_count,
            "estimated_render_sec": request.estimated_render_sec,
            "render_sla_met": render_sla_met,
            "audio_cache_sha256": audio_cache_sha,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="rendered",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="rendered",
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
            units=max(1, len(request.turns)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_scripts(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> AudioScriptListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return AudioScriptListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_script(
        self, *, tenant_id: str, run_id: str
    ) -> AudioScriptRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Audio script '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_script(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: AudioScriptUpdateRequest,
    ) -> AudioScriptRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Audio script '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        if request.turns is not None:
            speaker_count = validate_distinct_speakers(request.turns)
            payload["turns"] = [turn.model_dump() for turn in request.turns]
            payload["speaker_count"] = speaker_count

        current_turns = [
            ScriptTurn.model_validate(item) for item in payload.get("turns", [])
        ]
        raw_glossary = payload.get("pronunciation_glossary", {})
        glossary = {str(k): str(v) for k, v in raw_glossary.items()}
        payload["audio_cache_sha256"] = compute_audio_cache_sha256(
            tts_engine=str(payload.get("tts_engine", "kokoro_82m_cpu")),
            turns=current_turns,
            pronunciation_glossary=glossary,
        )
        payload["render_sla_met"] = (
            float(payload.get("estimated_render_sec", 0.0)) < 20.0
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

    async def delete_script(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Audio script '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "audio_script.validated",
                {
                    "run_id": record.id,
                    "speaker_count": payload.get("speaker_count"),
                    "tts_engine": payload.get("tts_engine"),
                },
            ),
            (
                "audio_script.rendered",
                {
                    "run_id": record.id,
                    "status": record.status,
                    "render_sla_met": payload.get("render_sla_met"),
                    "audio_cache_sha256": payload.get("audio_cache_sha256"),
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


_SERVICE_INSTANCE: Optional[AudioScriptStudioService] = None


def get_audio_script_studio_service() -> AudioScriptStudioService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = AudioScriptStudioService()
    return _SERVICE_INSTANCE


def reset_audio_script_studio_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
