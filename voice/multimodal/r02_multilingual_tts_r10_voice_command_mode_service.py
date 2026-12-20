"""Execution service for R41-F29 (R02 Multilingual TTS & R10 Voice Command Mode)."""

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
from voice.multimodal.r02_multilingual_tts_r10_voice_command_mode_adapter import (
    VoiceMultimodalRepository,
    plan_voice_chunks,
)
from voice.multimodal.r02_multilingual_tts_r10_voice_command_mode_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    VoiceSessionCreateRequest,
    VoiceSessionListResponse,
    VoiceSessionRunResponse,
    VoiceSessionUpdateRequest,
)


class VoiceMultimodalService:
    """Tenant-isolated multilingual TTS streaming & voice command mode service."""

    def __init__(self, repository: Optional[VoiceMultimodalRepository] = None) -> None:
        self.repository = repository or VoiceMultimodalRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> VoiceSessionRunResponse:
        p = json.loads(record.payload_json)
        raw_commands = p.get("detected_commands", [])
        detected_commands = (
            [str(cmd) for cmd in raw_commands] if isinstance(raw_commands, list) else []
        )
        return VoiceSessionRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            session_name=str(p.get("session_name", "")),
            locale=str(p.get("locale", "en-US")),
            codec=str(p.get("codec", "opus_24khz")),
            vad_threshold=float(p.get("vad_threshold", 0.55)),
            command_mode_enabled=bool(p.get("command_mode_enabled", True)),
            chunk_count=int(p.get("chunk_count", 1)),
            estimated_ttfa_ms=float(p.get("estimated_ttfa_ms", 0.0)),
            ttfa_sla_met=bool(p.get("ttfa_sla_met", False)),
            detected_commands=detected_commands,
            audio_plan_sha256=str(p.get("audio_plan_sha256", "")),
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
        request: VoiceSessionCreateRequest,
    ) -> tuple[VoiceSessionRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier voice session."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        plan = plan_voice_chunks(
            request.transcript_text,
            request.codec,
            request.vad_threshold,
        )
        detected_commands = (
            plan["detected_commands"] if request.command_mode_enabled else []
        )
        status = "streaming"
        run_id = f"f29-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "session_name": request.session_name,
            "locale": request.locale,
            "codec": request.codec,
            "vad_threshold": request.vad_threshold,
            "transcript_text": request.transcript_text,
            "command_mode_enabled": request.command_mode_enabled,
            "chunk_count": plan["chunk_count"],
            "estimated_ttfa_ms": plan["estimated_ttfa_ms"],
            "ttfa_sla_met": plan["ttfa_sla_met"],
            "detected_commands": detected_commands,
            "audio_plan_sha256": plan["audio_plan_sha256"],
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
            units=max(1, plan["chunk_count"]),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_sessions(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> VoiceSessionListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return VoiceSessionListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_session(
        self, *, tenant_id: str, run_id: str
    ) -> VoiceSessionRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Voice session '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_session(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: VoiceSessionUpdateRequest,
    ) -> VoiceSessionRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Voice session '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.locale is not None:
            payload["locale"] = request.locale
        if request.vad_threshold is not None:
            payload["vad_threshold"] = request.vad_threshold
        if request.command_mode_enabled is not None:
            payload["command_mode_enabled"] = request.command_mode_enabled

        command_mode_enabled = bool(payload.get("command_mode_enabled", True))
        plan = plan_voice_chunks(
            str(payload.get("transcript_text", "")),
            str(payload.get("codec", "opus_24khz")),
            float(payload.get("vad_threshold", 0.55)),
        )
        payload["chunk_count"] = plan["chunk_count"]
        payload["estimated_ttfa_ms"] = plan["estimated_ttfa_ms"]
        payload["ttfa_sla_met"] = plan["ttfa_sla_met"]
        payload["detected_commands"] = (
            plan["detected_commands"] if command_mode_enabled else []
        )
        payload["audio_plan_sha256"] = plan["audio_plan_sha256"]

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
            raise NotFoundError(f"Voice session '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "audio.chunks_planned",
                {
                    "run_id": record.id,
                    "locale": payload.get("locale"),
                    "codec": payload.get("codec"),
                    "chunk_count": payload.get("chunk_count"),
                    "audio_plan_sha256": payload.get("audio_plan_sha256"),
                },
            ),
            (
                "vad.endpointing_ready",
                {
                    "run_id": record.id,
                    "vad_threshold": payload.get("vad_threshold"),
                    "estimated_ttfa_ms": payload.get("estimated_ttfa_ms"),
                    "ttfa_sla_met": payload.get("ttfa_sla_met"),
                    "detected_commands": payload.get("detected_commands"),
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


_SERVICE_INSTANCE: Optional[VoiceMultimodalService] = None


def get_voice_multimodal_service() -> VoiceMultimodalService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = VoiceMultimodalService()
    return _SERVICE_INSTANCE


def reset_voice_multimodal_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
