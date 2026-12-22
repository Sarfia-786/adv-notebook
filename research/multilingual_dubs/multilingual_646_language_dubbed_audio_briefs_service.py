"""Execution service for R41-F51 (Multilingual 646-Language Dubbed Audio Briefs)."""

from __future__ import annotations

import hmac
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
from research.multilingual_dubs.multilingual_646_language_dubbed_audio_briefs_adapter import (
    MultilingualDubsRepository,
    compile_multilingual_dub_ssml,
    compute_dub_cache_sha256,
    validate_and_sign_voice_consent,
    validate_language_pair,
    verify_consent_receipt,
)
from research.multilingual_dubs.multilingual_646_language_dubbed_audio_briefs_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    DubScriptSegment,
    MultilingualDubCreateRequest,
    MultilingualDubListResponse,
    MultilingualDubRunResponse,
    MultilingualDubUpdateRequest,
    VerifyConsentRequest,
    VerifyConsentResponse,
)


class MultilingualDubsService:
    """Tenant-isolated multilingual 646-language dubbed audio briefs service."""

    def __init__(self, repository: Optional[MultilingualDubsRepository] = None) -> None:
        self.repository = repository or MultilingualDubsRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> MultilingualDubRunResponse:
        p = json.loads(record.payload_json)
        raw_segments = p.get("source_script_segments", [])
        segments = [DubScriptSegment.model_validate(item) for item in raw_segments]
        raw_glossary = p.get("pinned_glossary", {})
        glossary = {str(k): str(v) for k, v in raw_glossary.items()}
        estimated_dub_sec = float(p.get("estimated_dub_sec", 0.0))
        return MultilingualDubRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            brief_title=str(p.get("brief_title", "")),
            source_language=str(p.get("source_language", "")),
            target_languages=[str(lang) for lang in p.get("target_languages", [])],
            tts_engine=str(p.get("tts_engine", "kokoro_82m_cpu")),
            voice_profile=str(p.get("voice_profile", "neutral_broadcast_v1")),
            voice_clone_requested=bool(p.get("voice_clone_requested", False)),
            consent_subject_id=p.get("consent_subject_id"),
            consent_receipt_sha256=p.get("consent_receipt_sha256"),
            pinned_glossary=glossary,
            source_script_segments=segments,
            glossary_hits=int(p.get("glossary_hits", 0)),
            drift_prevented_count=int(p.get("drift_prevented_count", 0)),
            compiled_ssml=str(p.get("compiled_ssml", "<speak></speak>")),
            total_words=int(p.get("total_words", 0)),
            estimated_dub_sec=estimated_dub_sec,
            dub_sla_met=bool(p.get("dub_sla_met", estimated_dub_sec < 30.0)),
            dub_cache_sha256=str(p.get("dub_cache_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_dub(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: MultilingualDubCreateRequest,
    ) -> tuple[MultilingualDubRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        source_lang, target_langs = validate_language_pair(
            request.source_language, request.target_languages
        )
        consent_subject_id, consent_receipt_sha256 = validate_and_sign_voice_consent(
            tenant_id=tenant_id,
            voice_clone_requested=request.voice_clone_requested,
            voice_consent_token=request.voice_consent_token,
            consent_subject_id=request.consent_subject_id,
            voice_profile=request.voice_profile,
            source_language=source_lang,
            target_languages=target_langs,
        )

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier dub run."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        compiled = compile_multilingual_dub_ssml(
            source_language=source_lang,
            target_languages=target_langs,
            tts_engine=request.tts_engine,
            pinned_glossary=request.pinned_glossary,
            source_script_segments=request.source_script_segments,
        )
        dub_cache_sha = compute_dub_cache_sha256(
            source_language=source_lang,
            target_languages=target_langs,
            voice_profile=request.voice_profile,
            pinned_glossary=request.pinned_glossary,
            source_script_segments=request.source_script_segments,
        )

        run_id = f"f51-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        clean_token = (
            (request.voice_consent_token or "").strip()
            if request.voice_clone_requested
            else None
        )
        payload_obj: dict[str, Any] = {
            "brief_title": request.brief_title,
            "source_language": source_lang,
            "target_languages": target_langs,
            "tts_engine": request.tts_engine,
            "voice_profile": request.voice_profile,
            "voice_clone_requested": request.voice_clone_requested,
            "consent_subject_id": consent_subject_id,
            "voice_consent_token_sha256": (
                sha256_hex(clean_token) if clean_token else None
            ),
            "consent_receipt_sha256": consent_receipt_sha256,
            "pinned_glossary": dict(request.pinned_glossary),
            "source_script_segments": [
                seg.model_dump() for seg in request.source_script_segments
            ],
            "glossary_hits": compiled["glossary_hits"],
            "drift_prevented_count": compiled["drift_prevented_count"],
            "compiled_ssml": compiled["compiled_ssml"],
            "total_words": compiled["total_words"],
            "estimated_dub_sec": compiled["estimated_dub_sec"],
            "dub_sla_met": compiled["dub_sla_met"],
            "dub_cache_sha256": dub_cache_sha,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="synthesized",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="synthesized",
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
            units=max(1, len(target_langs) * len(request.source_script_segments)),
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

    async def list_dubs(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> MultilingualDubListResponse:
        bounded_limit = min(max(limit, 1), 200)
        bounded_offset = max(offset, 0)
        rows = await self.repository.list_by_tenant(
            tenant_id,
            limit=bounded_limit,
            offset=bounded_offset,
            status=status,
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return MultilingualDubListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=max(total, len(rows)),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_dub(
        self, *, tenant_id: str, run_id: str
    ) -> MultilingualDubRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Multilingual dub run '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_dub(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: MultilingualDubUpdateRequest,
    ) -> MultilingualDubRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Multilingual dub run '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        source_lang = str(payload.get("source_language", "en"))
        target_langs = [str(lang) for lang in payload.get("target_languages", [])]
        if request.target_languages is not None:
            source_lang, target_langs = validate_language_pair(
                source_lang, request.target_languages
            )
            payload["target_languages"] = target_langs

        tts_engine = (
            request.tts_engine
            if request.tts_engine is not None
            else str(payload.get("tts_engine", "kokoro_82m_cpu"))
        )
        voice_profile = (
            request.voice_profile
            if request.voice_profile is not None
            else str(payload.get("voice_profile", "neutral_broadcast_v1"))
        )
        glossary = (
            dict(request.pinned_glossary)
            if request.pinned_glossary is not None
            else {str(k): str(v) for k, v in payload.get("pinned_glossary", {}).items()}
        )
        segments = (
            request.source_script_segments
            if request.source_script_segments is not None
            else [
                DubScriptSegment.model_validate(item)
                for item in payload.get("source_script_segments", [])
            ]
        )

        compiled = compile_multilingual_dub_ssml(
            source_language=source_lang,
            target_languages=target_langs,
            tts_engine=tts_engine,
            pinned_glossary=glossary,
            source_script_segments=segments,
        )
        dub_cache_sha = compute_dub_cache_sha256(
            source_language=source_lang,
            target_languages=target_langs,
            voice_profile=voice_profile,
            pinned_glossary=glossary,
            source_script_segments=segments,
        )

        payload["tts_engine"] = tts_engine
        payload["voice_profile"] = voice_profile
        payload["pinned_glossary"] = glossary
        payload["source_script_segments"] = [seg.model_dump() for seg in segments]
        payload["glossary_hits"] = compiled["glossary_hits"]
        payload["drift_prevented_count"] = compiled["drift_prevented_count"]
        payload["compiled_ssml"] = compiled["compiled_ssml"]
        payload["total_words"] = compiled["total_words"]
        payload["estimated_dub_sec"] = compiled["estimated_dub_sec"]
        payload["dub_sla_met"] = compiled["dub_sla_met"]
        payload["dub_cache_sha256"] = dub_cache_sha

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

    async def delete_dub(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "deleted": True,
            "id": run_id,
            "tenant_id": tenant_id,
            "usage_refunded": False,
        }

    async def verify_consent(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: VerifyConsentRequest,
    ) -> VerifyConsentResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Multilingual dub run '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(record.payload_json)
        voice_clone_requested = bool(payload.get("voice_clone_requested", False))
        if not voice_clone_requested:
            return VerifyConsentResponse(
                schema_version=CONTRACT_VERSION,
                id=record.id,
                tenant_id=tenant_id,
                voice_clone_requested=False,
                consent_required=False,
                consent_verified=True,
                consent_subject_id=None,
                consent_receipt_sha256=None,
                reason="voice_clone_not_requested",
            )

        stored_receipt = str(payload.get("consent_receipt_sha256") or "")
        stored_subject = str(payload.get("consent_subject_id") or "")
        provided_token = (request.voice_consent_token or "").strip()
        provided_subject = (request.consent_subject_id or "").strip() or stored_subject
        provided_receipt = (request.consent_receipt_sha256 or "").strip()

        if not stored_receipt or not stored_subject:
            return VerifyConsentResponse(
                schema_version=CONTRACT_VERSION,
                id=record.id,
                tenant_id=tenant_id,
                voice_clone_requested=True,
                consent_required=True,
                consent_verified=False,
                consent_subject_id=stored_subject or None,
                consent_receipt_sha256=stored_receipt or None,
                reason="stored_consent_receipt_missing",
            )

        if provided_token:
            verified, _ = verify_consent_receipt(
                stored_receipt_sha256=stored_receipt,
                tenant_id=tenant_id,
                voice_consent_token=provided_token,
                consent_subject_id=provided_subject,
                voice_profile=str(payload.get("voice_profile", "neutral_broadcast_v1")),
                source_language=str(payload.get("source_language", "")),
                target_languages=[
                    str(lang) for lang in payload.get("target_languages", [])
                ],
            )
            if provided_receipt:
                verified = verified and hmac.compare_digest(
                    stored_receipt, provided_receipt
                )
            reason = "hmac_verified" if verified else "hmac_mismatch"
        elif provided_receipt:
            verified = hmac.compare_digest(stored_receipt, provided_receipt)
            reason = "receipt_digest_matched" if verified else "receipt_digest_mismatch"
        else:
            raise InvalidInputError(
                "Provide voice_consent_token or consent_receipt_sha256 to verify consent."
            )

        return VerifyConsentResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=tenant_id,
            voice_clone_requested=True,
            consent_required=True,
            consent_verified=verified,
            consent_subject_id=stored_subject,
            consent_receipt_sha256=stored_receipt,
            reason=reason,
        )

    async def probe_healthz(self, tenant_id: str) -> dict[str, Any]:
        probe = await self.repository.probe_healthz(tenant_id)
        return {
            "feature_id": FEATURE_ID,
            "schema_version": CONTRACT_VERSION,
            "status": "degraded" if probe.get("degraded") else "healthy",
            **probe,
            "otel_buffered_spans": self.repository.otel_buffer.count,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Multilingual dub run '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "multilingual_dub.validated",
                {
                    "run_id": record.id,
                    "source_language": payload.get("source_language"),
                    "target_languages": payload.get("target_languages"),
                    "voice_clone_requested": payload.get("voice_clone_requested"),
                },
            ),
            (
                "multilingual_dub.synthesized",
                {
                    "run_id": record.id,
                    "status": record.status,
                    "glossary_hits": payload.get("glossary_hits"),
                    "drift_prevented_count": payload.get("drift_prevented_count"),
                    "dub_sla_met": payload.get("dub_sla_met"),
                    "dub_cache_sha256": payload.get("dub_cache_sha256"),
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


_SERVICE_INSTANCE: Optional[MultilingualDubsService] = None


def get_multilingual_dubs_service() -> MultilingualDubsService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = MultilingualDubsService()
    return _SERVICE_INSTANCE


def reset_multilingual_dubs_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
