"""Service orchestration for R41-F65: Client-Facing Branded Read-Only Research Microsites."""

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
from research.research_microsites.research_microsites_adapter import (
    ResearchMicrositeRepository,
    build_branded_microsite,
)
from research.research_microsites.research_microsites_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    MicrositeCreateRequest,
    MicrositeListResponse,
    MicrositePublishRequest,
    MicrositePublishResponse,
    MicrositeRunResponse,
    MicrositeUpdateRequest,
)


class ResearchMicrositeService:
    """Orchestrates CRUD, branded microsite publishing, SSE streaming, and health for R41-F65."""

    def __init__(
        self, repository: Optional[ResearchMicrositeRepository] = None
    ) -> None:
        self.repository = repository or ResearchMicrositeRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> MicrositeRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return MicrositeRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            title=str(data.get("title", "")),
            brand_name=str(data.get("brand_name", "Adv Notebook")),
            access_gate_mode=str(data.get("access_gate_mode", "sso")),
            notebook_id=str(data.get("notebook_id", "nb-default")),
            rendered_html=str(data.get("rendered_html", "")),
            published_source_ids=list(data.get("published_source_ids", [])),
            excluded_private_source_ids=list(
                data.get("excluded_private_source_ids", [])
            ),
            microsite_sha256=str(data.get("microsite_sha256", rec.audit_checksum)),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_microsite(
        self,
        *,
        tenant_id: str,
        request: MicrositeCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> MicrositeRunResponse:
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

        run_id = f"msite-{uuid.uuid4().hex[:12]}"
        built = build_branded_microsite(
            run_id=run_id,
            tenant_id=tenant_id,
            title=request.title,
            brand_name=request.brand_name,
            access_mode=request.access_mode,
            sources=request.sources,
        )
        payload = {
            "title": built["title"],
            "brand_name": built["brand_name"],
            "access_gate_mode": built["access_gate_mode"],
            "notebook_id": request.notebook_id,
            "rendered_html": built["rendered_html"],
            "published_source_ids": built["published_source_ids"],
            "excluded_private_source_ids": built["excluded_private_source_ids"],
            "microsite_sha256": built["microsite_sha256"],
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
            audit_checksum=built["microsite_sha256"],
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
        self.spans.emit("r41_f65.create_microsite", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_microsites(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> MicrositeListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return MicrositeListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_microsite(
        self, *, tenant_id: str, run_id: str
    ) -> MicrositeRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Research microsite '{run_id}' not found.")
        return self._to_response(rec)

    async def update_microsite(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: MicrositeUpdateRequest,
    ) -> MicrositeRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Research microsite '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.title is not None:
            payload["title"] = request.title
        if request.brand_name is not None:
            payload["brand_name"] = request.brand_name
        if request.access_mode is not None:
            payload["access_gate_mode"] = request.access_mode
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

    async def delete_microsite(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Research microsite '{run_id}' not found.")
        return True

    async def publish_microsite(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: MicrositePublishRequest,
    ) -> MicrositePublishResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Research microsite '{run_id}' not found.")
        result = build_branded_microsite(
            run_id=run_id,
            tenant_id=tenant_id,
            title=request.title,
            brand_name=request.brand_name,
            access_mode=request.access_mode,
            sources=request.sources,
        )
        return MicrositePublishResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Research microsite '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.research_microsites.published",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[ResearchMicrositeService] = None


def get_research_microsites_service() -> ResearchMicrositeService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = ResearchMicrositeService()
    return _service_singleton
