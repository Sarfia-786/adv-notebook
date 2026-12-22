"""Service orchestration for R41-F61: Publication-Grade R01 PDF, LaTeX & BibTeX/RIS Export."""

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
from research.publication_export.publication_export_adapter import (
    PublicationExportRepository,
    compile_publication_bundle,
)
from research.publication_export.publication_export_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    PublicationExportActionRequest,
    PublicationExportActionResponse,
    PublicationExportCreateRequest,
    PublicationExportListResponse,
    PublicationExportRunResponse,
    PublicationExportUpdateRequest,
)


class PublicationExportService:
    """Orchestrates CRUD, BibTeX/RIS/LaTeX export, SSE streaming, and health for R41-F61."""

    def __init__(
        self, repository: Optional[PublicationExportRepository] = None
    ) -> None:
        self.repository = repository or PublicationExportRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> PublicationExportRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return PublicationExportRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            title=str(data.get("title", "")),
            export_format=str(data.get("export_format", "bibtex")),
            citation_count=int(data.get("citation_count", 0)),
            valid_doi_count=int(data.get("valid_doi_count", 0)),
            invalid_doi_keys=list(data.get("invalid_doi_keys", [])),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_export(
        self,
        *,
        tenant_id: str,
        request: PublicationExportCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> PublicationExportRunResponse:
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

        run_id = f"pub-{uuid.uuid4().hex[:12]}"
        compiled = compile_publication_bundle(
            run_id=run_id,
            tenant_id=tenant_id,
            title=request.title,
            body_markdown=request.body_markdown,
            citations=request.citations,
        )
        payload = {
            "title": request.title,
            "export_format": request.export_format,
            "citation_count": len(request.citations),
            "valid_doi_count": compiled["valid_doi_count"],
            "invalid_doi_keys": compiled["invalid_doi_keys"],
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
            audit_checksum=compiled["export_sha256"],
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
        self.spans.emit("r41_f61.create_export", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_exports(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> PublicationExportListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return PublicationExportListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_export(
        self, *, tenant_id: str, run_id: str
    ) -> PublicationExportRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Publication export '{run_id}' not found.")
        return self._to_response(rec)

    async def update_export(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PublicationExportUpdateRequest,
    ) -> PublicationExportRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Publication export '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.title is not None:
            payload["title"] = request.title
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

    async def delete_export(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Publication export '{run_id}' not found.")
        return True

    async def compile_export(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PublicationExportActionRequest,
    ) -> PublicationExportActionResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Publication export '{run_id}' not found.")
        result = compile_publication_bundle(
            run_id=run_id,
            tenant_id=tenant_id,
            title=request.title,
            body_markdown=request.body_markdown,
            citations=request.citations,
        )
        return PublicationExportActionResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Publication export '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.publication_export.compiled",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[PublicationExportService] = None


def get_publication_export_service() -> PublicationExportService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = PublicationExportService()
    return _service_singleton
