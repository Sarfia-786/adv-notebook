"""Pydantic v2 contract schemas for R41-F45 (Visual Bounding-Box PDF & Slide Citation Grounding)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F45"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_bbox_citations_f45"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/visual-bounding-box-pdf-slide-citation-grounding"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/bbox-citations"
EVENT_TYPE = "com.strataiq.r41.visual_bounding_box_pdf_slide_citation_grounding.v1"

BboxCitationStatus = Literal["grounded", "needs_review", "revoked"]


class BboxAnchor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_uuid: str = Field(min_length=4, max_length=64)
    page_number: int = Field(ge=1, le=50000)
    x0: float = Field(ge=0.0, le=1.0)
    y0: float = Field(ge=0.0, le=1.0)
    x1: float = Field(ge=0.0, le=1.0)
    y1: float = Field(ge=0.0, le=1.0)
    deskew_deg: float = Field(default=0.0, ge=-45.0, le=45.0)


class BboxCitationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=2, max_length=120)
    claim_text: str = Field(min_length=4, max_length=2000)
    anchors: list[BboxAnchor] = Field(min_length=1, max_length=32)
    jump_accuracy_pct: float = Field(default=98.4, ge=0.0, le=100.0)


class BboxCitationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    jump_accuracy_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    status_override: Optional[BboxCitationStatus] = None


class BboxCitationRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    source_id: str
    claim_text: str
    anchors: list[BboxAnchor]
    jump_accuracy_pct: float
    accuracy_sla_met: bool
    span_binding_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class BboxCitationListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[BboxCitationRunResponse]
    total: int
    degraded: bool = False
