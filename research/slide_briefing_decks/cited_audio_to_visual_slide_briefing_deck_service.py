"""Execution service for R41-F52 (Cited Audio-to-Visual Slide Briefing Deck)."""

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
    validate_status_transition,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError
from research.slide_briefing_decks.cited_audio_to_visual_slide_briefing_deck_adapter import (
    SlideBriefingDeckRepository,
    build_export_metadata,
    compile_and_validate_slides,
    estimate_deck_render_sec,
    render_deck_artifact_bytes,
)
from research.slide_briefing_decks.cited_audio_to_visual_slide_briefing_deck_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    CompiledSlideFrame,
    SlideBriefingDeckCreateRequest,
    SlideBriefingDeckListResponse,
    SlideBriefingDeckRunResponse,
    SlideBriefingDeckUpdateRequest,
)


class SlideBriefingDeckService:
    """Tenant-isolated cited audio-to-visual slide briefing deck service."""

    def __init__(
        self, repository: Optional[SlideBriefingDeckRepository] = None
    ) -> None:
        self.repository = repository or SlideBriefingDeckRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> SlideBriefingDeckRunResponse:
        p = json.loads(record.payload_json)
        slides = [CompiledSlideFrame.model_validate(s) for s in p.get("slides", [])]
        est = float(p.get("estimated_render_sec", 0.0))
        return SlideBriefingDeckRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            deck_title=str(p.get("deck_title", "")),
            audio_episode_id=str(p.get("audio_episode_id", "")),
            export_format=str(p.get("export_format", "pdf")),
            max_words_per_slide=int(p.get("max_words_per_slide", 40)),
            slide_count=int(p.get("slide_count", len(slides))),
            condensed_slide_count=int(p.get("condensed_slide_count", 0)),
            total_citation_count=int(p.get("total_citation_count", 0)),
            total_audio_duration_ms=int(p.get("total_audio_duration_ms", 0)),
            estimated_render_sec=est,
            render_sla_met=bool(p.get("render_sla_met", est < 45.0)),
            export_sha256=str(p.get("export_sha256", "")),
            export_bytes_len=int(p.get("export_bytes_len", 0)),
            slides=slides,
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
        request: SlideBriefingDeckCreateRequest,
    ) -> tuple[SlideBriefingDeckRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        compiled, condensed_count, total_citations, total_audio_ms = (
            compile_and_validate_slides(
                request.slides,
                max_words_per_slide=request.max_words_per_slide,
                strict_word_cap=request.strict_word_cap,
                auto_condense=request.auto_condense,
            )
        )

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier briefing deck."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        export_meta = build_export_metadata(
            deck_title=request.deck_title,
            audio_episode_id=request.audio_episode_id,
            export_format=request.export_format,
            slides=compiled,
        )
        est_sec = estimate_deck_render_sec(len(compiled), request.export_format)
        run_id = f"f52-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "deck_title": request.deck_title,
            "audio_episode_id": request.audio_episode_id,
            "export_format": request.export_format,
            "max_words_per_slide": request.max_words_per_slide,
            "slide_count": len(compiled),
            "condensed_slide_count": condensed_count,
            "total_citation_count": total_citations,
            "total_audio_duration_ms": total_audio_ms,
            "estimated_render_sec": est_sec,
            "render_sla_met": est_sec < 45.0,
            "export_sha256": export_meta["export_sha256"],
            "export_bytes_len": export_meta["export_bytes_len"],
            "slides": [s.model_dump() for s in compiled],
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
            units=max(1, len(compiled)),
            idempotency_key=clean_key,
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repository.otel_buffer.emit(
            "r41_f52.create_deck",
            attributes={
                "feature_id": FEATURE_ID,
                "tenant_id": tenant_id,
                "run_id": run_id,
                "slide_count": len(compiled),
                "export_format": request.export_format,
                "latency_ms": round(latency_ms, 3),
            },
        )
        return self._to_response(record, replayed=False, latency_ms=latency_ms), False

    async def get_deck(
        self, *, tenant_id: str, run_id: str
    ) -> SlideBriefingDeckRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Slide briefing deck '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def download_deck_artifact(
        self, *, tenant_id: str, run_id: str
    ) -> tuple[bytes, str, str]:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Slide briefing deck '{run_id}' not found.")
        p = json.loads(record.payload_json)
        slides = [CompiledSlideFrame.model_validate(s) for s in p.get("slides", [])]
        export_format = str(p.get("export_format", "pdf"))
        raw, media_type, _ = render_deck_artifact_bytes(
            deck_title=str(p.get("deck_title", "Briefing Deck")),
            audio_episode_id=str(p.get("audio_episode_id", "")),
            export_format=export_format,
            slides=slides,
        )
        ext = export_format if export_format in ("pdf", "html", "json") else "pdf"
        return raw, media_type, f"{run_id}.{ext}"

    async def list_decks(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> SlideBriefingDeckListResponse:
        t0 = time.perf_counter()
        records = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        elapsed = (time.perf_counter() - t0) * 1000.0
        return SlideBriefingDeckListResponse(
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
        request: SlideBriefingDeckUpdateRequest,
    ) -> SlideBriefingDeckRunResponse:
        t0 = time.perf_counter()
        current = await self.repository.get_by_id(tenant_id, run_id)
        if current is None:
            raise NotFoundError(f"Slide briefing deck '{run_id}' not found.")
        if current.version != request.expected_version:
            raise ConflictError(
                f"Optimistic lock mismatch: expected version {request.expected_version}, found {current.version}."
            )
        p = json.loads(current.payload_json)
        max_words = int(p.get("max_words_per_slide", 40))
        if request.deck_title is not None:
            p["deck_title"] = request.deck_title
        if request.export_format is not None:
            p["export_format"] = request.export_format
        if request.slides is not None:
            compiled, condensed_count, total_citations, total_audio_ms = (
                compile_and_validate_slides(
                    request.slides,
                    max_words_per_slide=max_words,
                    strict_word_cap=False,
                    auto_condense=True,
                )
            )
            p["slides"] = [s.model_dump() for s in compiled]
            p["slide_count"] = len(compiled)
            p["condensed_slide_count"] = condensed_count
            p["total_citation_count"] = total_citations
            p["total_audio_duration_ms"] = total_audio_ms
        else:
            compiled = [
                CompiledSlideFrame.model_validate(s) for s in p.get("slides", [])
            ]

        export_meta = build_export_metadata(
            deck_title=str(p["deck_title"]),
            audio_episode_id=str(p["audio_episode_id"]),
            export_format=str(p["export_format"]),
            slides=compiled,
        )
        est_sec = estimate_deck_render_sec(len(compiled), str(p["export_format"]))
        p["estimated_render_sec"] = est_sec
        p["render_sla_met"] = est_sec < 45.0
        p["export_sha256"] = export_meta["export_sha256"]
        p["export_bytes_len"] = export_meta["export_bytes_len"]

        new_status = request.status_override or current.status
        validate_status_transition(current.status, new_status)
        new_version = current.version + 1
        new_payload_json = canonical_json(p)
        new_checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=new_status,
            version=new_version,
            payload_json=new_payload_json,
            previous_checksum=current.audit_checksum,
        )
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=new_status,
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
            raise NotFoundError(f"Slide briefing deck '{run_id}' not found.")
        return {
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_ledger_refunded": False,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }

    async def health_status(self, tenant_id: str) -> dict[str, Any]:
        return await self.repository.probe_healthz(tenant_id)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Slide briefing deck '{run_id}' not found.")
        resp = self._to_response(record)
        for stage in ("synced", "compiled", resp.status):
            env = CloudEventEnvelope(
                type=EVENT_TYPE,
                source=CANONICAL_ROUTE,
                subject=run_id,
                data={
                    "stage": stage,
                    "run_id": run_id,
                    "slide_count": resp.slide_count,
                    "export_sha256": resp.export_sha256,
                    "render_sla_met": resp.render_sla_met,
                },
            )
            yield f"event: {stage}\ndata: {env.model_dump_json()}\n\n"


_service_singleton: Optional[SlideBriefingDeckService] = None


def get_slide_briefing_deck_service() -> SlideBriefingDeckService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = SlideBriefingDeckService()
    return _service_singleton
