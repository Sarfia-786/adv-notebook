"""Execution service for R41-F24 (R01 Deterministic PDF & Branded Report Export)."""

from __future__ import annotations

import base64
import json
import re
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
from export.pdf.r01_deterministic_pdf_branded_report_export_adapter import (
    PdfExportRepository,
    compute_deterministic_pdf_digest,
    render_deterministic_pdf_bytes,
    serialize_report_ast_to_html,
    validate_brand_or_callback_url,
)
from export.pdf.r01_deterministic_pdf_branded_report_export_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    PdfExportCreateRequest,
    PdfExportListResponse,
    PdfExportRunResponse,
    PdfExportUpdateRequest,
    ReportSectionInput,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_pdf_filename(report_title: str, run_id: str) -> str:
    slug = _SAFE_FILENAME_RE.sub("-", report_title.strip()).strip("-").lower()
    if not slug:
        slug = run_id
    return f"{slug[:64]}.pdf"


class PdfExportService:
    """Tenant-isolated deterministic PDF & branded report export service."""

    def __init__(self, repository: Optional[PdfExportRepository] = None) -> None:
        self.repository = repository or PdfExportRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> PdfExportRunResponse:
        p = json.loads(record.payload_json)
        brand_logo_raw = p.get("brand_logo_url")
        callback_raw = p.get("callback_url")
        return PdfExportRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            report_title=str(p.get("report_title", "")),
            template_theme=str(p.get("template_theme", "executive_brief")),
            pdf_standard=str(p.get("pdf_standard", "PDF/A-2b")),
            section_count=int(p.get("section_count", 0)),
            citation_count=int(p.get("citation_count", 0)),
            brand_logo_url=str(brand_logo_raw) if brand_logo_raw is not None else None,
            callback_url=str(callback_raw) if callback_raw is not None else None,
            html_byte_length=int(p.get("html_byte_length", 0)),
            estimated_page_count=int(p.get("estimated_page_count", 1)),
            deterministic_pdf_digest=str(p.get("deterministic_pdf_digest", "")),
            rendered_html=str(p.get("rendered_html", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_export(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: PdfExportCreateRequest,
    ) -> tuple[PdfExportRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        validated_brand_logo: Optional[str] = None
        if request.brand_logo_url is not None:
            validated_brand_logo = validate_brand_or_callback_url(
                request.brand_logo_url, field_name="brand_logo_url"
            )
        validated_callback: Optional[str] = None
        if request.callback_url is not None:
            validated_callback = validate_brand_or_callback_url(
                request.callback_url, field_name="callback_url"
            )

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier PDF export."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        rendered_html = serialize_report_ast_to_html(
            report_title=request.report_title,
            template_theme=request.template_theme,
            pdf_standard=request.pdf_standard,
            sections=request.sections,
            brand_logo_url=validated_brand_logo,
        )
        pdf_bytes = render_deterministic_pdf_bytes(
            report_title=request.report_title,
            template_theme=request.template_theme,
            pdf_standard=request.pdf_standard,
            sections=request.sections,
            brand_logo_url=validated_brand_logo,
        )
        section_count = len(request.sections)
        citation_count = sum(len(s.citation_ids) for s in request.sections)
        html_bytes = len(rendered_html.encode("utf-8"))
        total_body_chars = sum(
            len(s.heading) + len(s.body_markdown) for s in request.sections
        )
        estimated_page_count = max(1, (total_body_chars + 2499) // 2500)
        digest = compute_deterministic_pdf_digest(
            tenant_id=tenant_id,
            report_title=request.report_title,
            template_theme=request.template_theme,
            pdf_standard=request.pdf_standard,
            rendered_html=rendered_html,
            section_count=section_count,
            citation_count=citation_count,
            brand_logo_url=validated_brand_logo,
            pdf_bytes=pdf_bytes,
        )

        status: str = "rendered"
        run_id = f"r01-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "report_title": request.report_title,
            "template_theme": request.template_theme,
            "pdf_standard": request.pdf_standard,
            "section_count": section_count,
            "citation_count": citation_count,
            "brand_logo_url": validated_brand_logo,
            "callback_url": validated_callback,
            "html_byte_length": html_bytes,
            "estimated_page_count": estimated_page_count,
            "deterministic_pdf_digest": digest,
            "rendered_html": rendered_html,
            "pdf_artifact_b64": base64.b64encode(pdf_bytes).decode("ascii"),
            "sections": [s.model_dump() for s in request.sections],
            "metadata": request.metadata,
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
        saved = await self.repository.create(
            PersistedFeatureRecord(
                id=run_id,
                tenant_id=tenant_id,
                idempotency_key=clean_key,
                request_fingerprint=fingerprint,
                status=status,
                payload_json=payload_json,
                audit_checksum=checksum,
                version=1,
                created_at=now,
                updated_at=now,
            )
        )
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=saved.id,
            units=max(1, estimated_page_count),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                saved, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def get_export(self, *, tenant_id: str, run_id: str) -> PdfExportRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"PDF export '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def get_export_pdf_bytes(
        self, *, tenant_id: str, run_id: str
    ) -> tuple[bytes, str]:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"PDF export '{run_id}' not found.")
        p: dict[str, Any] = json.loads(record.payload_json)
        report_title = str(p.get("report_title", run_id))
        filename = _safe_pdf_filename(report_title, run_id)
        encoded = p.get("pdf_artifact_b64")
        if isinstance(encoded, str) and encoded:
            return base64.b64decode(encoded.encode("ascii")), filename

        raw_sections = p.get("sections", [])
        parsed_sections = [
            ReportSectionInput.model_validate(item) for item in raw_sections
        ]
        brand_logo_raw = p.get("brand_logo_url")
        brand_logo_val: Optional[str] = (
            str(brand_logo_raw) if brand_logo_raw is not None else None
        )
        pdf_bytes = render_deterministic_pdf_bytes(
            report_title=report_title,
            template_theme=str(p.get("template_theme", "executive_brief")),
            pdf_standard=str(p.get("pdf_standard", "PDF/A-2b")),
            sections=parsed_sections,
            brand_logo_url=brand_logo_val,
        )
        return pdf_bytes, filename

    async def list_exports(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> PdfExportListResponse:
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
        return PdfExportListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_export(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PdfExportUpdateRequest,
    ) -> PdfExportRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"PDF export '{run_id}' not found.")
        p: dict[str, Any] = json.loads(existing.payload_json)
        if request.template_theme is not None and request.template_theme != p.get(
            "template_theme"
        ):
            p["template_theme"] = request.template_theme
            raw_sections = p.get("sections", [])
            parsed_sections = [
                ReportSectionInput.model_validate(item) for item in raw_sections
            ]
            brand_logo_raw = p.get("brand_logo_url")
            brand_logo_val: Optional[str] = (
                str(brand_logo_raw) if brand_logo_raw is not None else None
            )
            rendered_html = serialize_report_ast_to_html(
                report_title=str(p.get("report_title", "")),
                template_theme=request.template_theme,
                pdf_standard=str(p.get("pdf_standard", "PDF/A-2b")),
                sections=parsed_sections,
                brand_logo_url=brand_logo_val,
            )
            pdf_bytes = render_deterministic_pdf_bytes(
                report_title=str(p.get("report_title", "")),
                template_theme=request.template_theme,
                pdf_standard=str(p.get("pdf_standard", "PDF/A-2b")),
                sections=parsed_sections,
                brand_logo_url=brand_logo_val,
            )
            p["rendered_html"] = rendered_html
            p["html_byte_length"] = len(rendered_html.encode("utf-8"))
            p["pdf_artifact_b64"] = base64.b64encode(pdf_bytes).decode("ascii")
            p["deterministic_pdf_digest"] = compute_deterministic_pdf_digest(
                tenant_id=tenant_id,
                report_title=str(p.get("report_title", "")),
                template_theme=request.template_theme,
                pdf_standard=str(p.get("pdf_standard", "PDF/A-2b")),
                rendered_html=rendered_html,
                section_count=int(p.get("section_count", 0)),
                citation_count=int(p.get("citation_count", 0)),
                brand_logo_url=brand_logo_val,
                pdf_bytes=pdf_bytes,
            )
        next_status: str = request.status_override or existing.status
        payload_json = canonical_json(p)
        checksum = compute_audit_checksum(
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
            audit_checksum=checksum,
        )
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def delete_export(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_export(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "pdf.ast_serialized",
                {
                    "template_theme": run.template_theme,
                    "section_count": run.section_count,
                    "html_byte_length": run.html_byte_length,
                },
            ),
            (
                "pdf.digest_computed",
                {
                    "pdf_standard": run.pdf_standard,
                    "deterministic_pdf_digest": run.deterministic_pdf_digest,
                    "estimated_page_count": run.estimated_page_count,
                },
            ),
            (
                "pdf.export_ready",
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
            "schema_version": CONTRACT_VERSION,
            "status": "degraded" if degraded else "healthy",
            "circuit_state": breaker.state.value,
            "failure_count": breaker.failure_count,
            "otel_buffered_spans": self.repository.otel_buffer.count,
        }


_DEFAULT_SERVICE: Optional[PdfExportService] = None


def get_pdf_export_service() -> PdfExportService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = PdfExportService()
    return _DEFAULT_SERVICE


def reset_pdf_export_service() -> None:
    global _DEFAULT_SERVICE
    _DEFAULT_SERVICE = None
