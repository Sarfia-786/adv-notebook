"""Versioned Pydantic v2 schemas for R41-F24 (R01 Deterministic PDF & Branded Report Export)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F24"
CONTRACT_VERSION = "contracts.pdf.render.http.v1"
TABLE_NAME = "adv_notebook_document_export_jobs_f24"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r01-deterministic-pdf-branded-report-export"
ALIAS_ROUTE = "/api/v2/adv_notebook/pdf-export"
EVENT_TYPE = "com.strataiq.r41.r01_deterministic_pdf_branded_report_export.v1"


class ReportSectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heading: str = Field(..., min_length=1, max_length=160)
    body_markdown: str = Field(..., min_length=1, max_length=16000)
    citation_ids: list[str] = Field(default_factory=list)


class PdfExportCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["contracts.pdf.render.http.v1", "internal.core.v1"] = (
        "contracts.pdf.render.http.v1"
    )
    report_title: str = Field(..., min_length=1, max_length=160)
    template_theme: Literal[
        "executive_brief", "academic_paper", "legal_vdr", "board_deck"
    ] = "executive_brief"
    pdf_standard: Literal["PDF/A-2b", "PDF/A-1b", "PDF-1.7"] = "PDF/A-2b"
    sections: list[ReportSectionInput] = Field(..., min_length=1, max_length=64)
    brand_logo_url: Optional[str] = None
    callback_url: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class PdfExportUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    template_theme: Optional[
        Literal["executive_brief", "academic_paper", "legal_vdr", "board_deck"]
    ] = None
    status_override: Optional[Literal["queued", "rendered", "delivered", "failed"]] = (
        None
    )


class PdfExportRunResponse(BaseModel):
    schema_version: str = "contracts.pdf.render.http.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    report_title: str
    template_theme: str
    pdf_standard: str
    section_count: int
    citation_count: int
    brand_logo_url: Optional[str] = None
    callback_url: Optional[str] = None
    html_byte_length: int
    estimated_page_count: int
    deterministic_pdf_digest: str
    rendered_html: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class PdfExportListResponse(BaseModel):
    schema_version: str = "contracts.pdf.render.http.v1"
    tenant_id: str
    items: list[PdfExportRunResponse]
    total: int
