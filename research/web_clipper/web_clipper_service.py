"""Service orchestration for R41-F56: One-Click Browser Clipper & Deep-Web Research Harvester."""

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
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError
from open_notebook.utils.url_validation import validate_url
from research.web_clipper.web_clipper_adapter import (
    WebClipperRepository,
    clip_html_to_cited_markdown,
)
from research.web_clipper.web_clipper_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    WebClipActionRequest,
    WebClipActionResponse,
    WebClipperCreateRequest,
    WebClipperListResponse,
    WebClipperRunResponse,
    WebClipperUpdateRequest,
)


class WebClipperService:
    """Orchestrates CRUD, DOM clipping, SSE streaming, and health for R41-F56."""

    def __init__(self, repository: Optional[WebClipperRepository] = None) -> None:
        self.repository = repository or WebClipperRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> WebClipperRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return WebClipperRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            source_url=str(data.get("source_url", "")),
            page_title=str(data.get("page_title", "")),
            notebook_id=str(data.get("notebook_id", "nb-default")),
            clean_markdown=str(data.get("clean_markdown", "")),
            citation_anchor=str(data.get("citation_anchor", "")),
            word_count=int(data.get("word_count", 0)),
            spa_fallback_recommended=bool(data.get("spa_fallback_recommended", False)),
            user_session_only=bool(data.get("user_session_only", True)),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def _validate_remote_url(self, url: str) -> None:
        try:
            await validate_url(url, "web_clipper")
        except ValueError as exc:
            raise InvalidInputError(f"Blocked unsafe clip URL: {exc}") from exc

    async def create_clip(
        self,
        *,
        tenant_id: str,
        request: WebClipperCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> WebClipperRunResponse:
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

        await self._validate_remote_url(request.source_url)
        run_id = f"clip-{uuid.uuid4().hex[:12]}"
        clipped = clip_html_to_cited_markdown(
            run_id=run_id,
            tenant_id=tenant_id,
            source_url=request.source_url,
            raw_html=request.raw_html or f"<p>{request.page_title}</p>",
            strip_noise=True,
            user_session_only=request.user_session_only,
        )
        payload = {
            "source_url": clipped["source_url"],
            "page_title": request.page_title,
            "notebook_id": request.notebook_id,
            "clean_markdown": clipped["clean_markdown"],
            "citation_anchor": clipped["citation_anchor"],
            "word_count": clipped["word_count"],
            "spa_fallback_recommended": clipped["spa_fallback_recommended"],
            "user_session_only": request.user_session_only,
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
            audit_checksum=clipped["content_sha256"],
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
        self.spans.emit("r41_f56.create_clip", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_clips(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> WebClipperListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return WebClipperListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_clip(self, *, tenant_id: str, run_id: str) -> WebClipperRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Web clip '{run_id}' not found.")
        return self._to_response(rec)

    async def update_clip(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: WebClipperUpdateRequest,
    ) -> WebClipperRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Web clip '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.page_title is not None:
            payload["page_title"] = request.page_title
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

    async def delete_clip(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Web clip '{run_id}' not found.")
        return True

    async def execute_clip(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: WebClipActionRequest,
    ) -> WebClipActionResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Web clip '{run_id}' not found.")
        await self._validate_remote_url(request.source_url)
        result = clip_html_to_cited_markdown(
            run_id=run_id,
            tenant_id=tenant_id,
            source_url=request.source_url,
            raw_html=request.raw_html,
            strip_noise=request.strip_noise,
            user_session_only=request.user_session_only,
        )
        return WebClipActionResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Web clip '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.web_clipper.clipped",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[WebClipperService] = None


def get_web_clipper_service() -> WebClipperService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = WebClipperService()
    return _service_singleton
