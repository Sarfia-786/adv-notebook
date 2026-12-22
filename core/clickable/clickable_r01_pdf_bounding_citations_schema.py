"""Schema definitions for R41-F04: Clickable R01 PDF Bounding Citations."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

FEATURE_ID = "R41-F04"
ENTITY_TABLE = "adv_notebook_core_f04_state_f04"
EVENT_TYPE = "com.strataiq.r41.clickable_r01_pdf_bounding_citations.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/clickable-r01-pdf-bounding-citations"


class PdfSpanInput(BaseModel):
    """Normalized PDF bounding box span input."""

    model_config = ConfigDict(extra="forbid")

    page: int = Field(..., ge=1, le=50000)
    x0: float = Field(..., ge=0.0, le=1.0)
    y0: float = Field(..., ge=0.0, le=1.0)
    x1: float = Field(..., ge=0.0, le=1.0)
    y1: float = Field(..., ge=0.0, le=1.0)
    quote: str = Field(..., min_length=1, max_length=2000)
    raw_score: float = Field(default=0.85, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _validate_bounding_box(self) -> PdfSpanInput:
        if self.x1 <= self.x0:
            raise ValueError("x1 must be strictly greater than x0")
        if self.y1 <= self.y0:
            raise ValueError("y1 must be strictly greater than y0")
        return self


class PdfCitationCreateRequest(BaseModel):
    """Request payload for creating a clickable PDF bounding citation extraction."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["internal.core.v1"] = "internal.core.v1"
    source_id: str = Field(..., min_length=1, max_length=128)
    document_sha256: str = Field(..., min_length=64, max_length=64)
    spans: list[PdfSpanInput] = Field(..., min_length=1, max_length=100)
    webhook_url: Optional[str] = None
    min_confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class PdfCitationUpdateRequest(BaseModel):
    """Request payload for updating citation verification state with optimistic locking."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    verified_span_ids: list[str] = Field(default_factory=list)
    min_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class GroundedCitationSpan(BaseModel):
    """Deterministic, confidence-calibrated, SHA-256 grounded PDF citation span."""

    span_id: str
    page: int
    bbox: list[float]
    quote: str
    calibrated_confidence: float
    grounding_sha256: str
    verified: bool = False


class PdfCitationRunResponse(BaseModel):
    """Response model for a persisted PDF bounding citation extraction run."""

    schema_version: str
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    source_id: str
    document_sha256: str
    citations: list[GroundedCitationSpan]
    filtered_count: int
    webhook_url: Optional[str] = None
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class PdfCitationListResponse(BaseModel):
    """Paginated list response for tenant PDF citation extractions."""

    schema_version: str
    tenant_id: str
    items: list[PdfCitationRunResponse]
    total: int
