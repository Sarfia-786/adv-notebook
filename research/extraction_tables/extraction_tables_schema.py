"""Pydantic v2 schemas for R41-F59 (Structured Extraction Tables - Lit Review / Due Diligence)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F59"
TABLE_NAME = "adv_notebook_extraction_tables_f59"
CONTRACT_VERSION = "r41-f59.v1"
EVENT_TYPE = "com.strataiq.r41.structured_extraction_tables_lit_review_due_diligence.v1"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/structured-extraction-tables-lit-review-due-diligence"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f59"


class ExtractionColumnSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=120)
    keywords: list[str] = Field(default_factory=list)
    required: bool = True


class ExtractionDocumentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: str = Field(..., min_length=1, max_length=128)
    title: str = Field(..., min_length=1, max_length=240)
    text: str = Field(..., min_length=1)


class ExtractionTableCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=2, max_length=180)
    description: str = Field(default="", max_length=1000)
    columns: list[ExtractionColumnSpec] = Field(default_factory=list)
    documents: list[ExtractionDocumentInput] = Field(default_factory=list)


class ExtractionTableUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    title: Optional[str] = Field(default=None, min_length=2, max_length=180)
    description: Optional[str] = Field(default=None, max_length=1000)
    columns: Optional[list[ExtractionColumnSpec]] = None
    status_override: Optional[Literal["draft", "active", "completed", "archived"]] = (
        None
    )


class ExtractionGridRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    columns: list[ExtractionColumnSpec] = Field(min_length=1)
    documents: list[ExtractionDocumentInput] = Field(min_length=1)


class ExtractionCell(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: str
    value: str
    source_id: str
    citation: str
    span_sha256: str
    grounded: bool


class ExtractionRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: str
    title: str
    cells: dict[str, ExtractionCell]


class ExtractionGridResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    run_id: str
    tenant_id: str
    columns: list[str]
    rows: list[ExtractionRow]
    completeness_ratio: float
    missing_cell_count: int
    total_cell_count: int
    csv_export: str
    matrix_sha256: str


class ExtractionTableRunResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    title: str
    description: str
    columns: list[ExtractionColumnSpec]
    document_count: int
    completeness_ratio: float
    missing_cell_count: int
    matrix_sha256: str
    last_extraction: Optional[dict[str, Any]] = None
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class ExtractionTableListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    items: list[ExtractionTableRunResponse]
    total: int
    limit: int
    offset: int
    degraded: bool = False
