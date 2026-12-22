"""Versioned Pydantic v2 schemas for R41-F07 (Structured Literature Evidence Matrix)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from core.prod_kernel import SCHEMA_VERSION

FEATURE_ID = "R41-F07"
ENTITY_TABLE = "adv_notebook_core_f07_state_f07"
EVENT_TYPE = "com.strataiq.r41.structured_literature_evidence_matrix.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/structured-literature-evidence-matrix"
ALIAS_ROUTE = "/api/v2/adv_notebook/evidence-matrix"


class EvidenceCellInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., min_length=1, max_length=128)
    column_key: str = Field(..., min_length=1, max_length=64)
    claim: str = Field(..., min_length=1, max_length=2000)
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    supporting_quote: str = Field(..., min_length=1, max_length=2000)


class EvidenceMatrixCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["internal.core.v1"] = "internal.core.v1"
    matrix_title: str = Field(..., min_length=1, max_length=256)
    columns: list[str] = Field(..., min_length=1, max_length=32)
    cells: list[EvidenceCellInput] = Field(..., min_length=1, max_length=200)
    webhook_url: Optional[str] = None
    schedule_cron: Optional[str] = Field(default=None, max_length=64)
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvidenceMatrixUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    additional_cells: list[EvidenceCellInput] = Field(
        default_factory=list, max_length=100
    )
    status_override: Optional[Literal["completed", "paused", "archived"]] = None


class EvidenceMatrixRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    matrix_title: str
    columns: list[str]
    row_count: int
    cell_count: int
    matrix_digest: str
    webhook_url: Optional[str] = None
    schedule_cron: Optional[str] = None
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class EvidenceMatrixListResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    tenant_id: str
    items: list[EvidenceMatrixRunResponse]
    total: int
