"""Pydantic v2 schemas for R41-F62: Executive Briefing Memo & Redlined Policy Brief Builder."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F62"
TABLE_NAME = "adv_notebook_executive_memo_f62"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/executive-briefing-memo-redlined-policy-brief-builder"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f62"
SCHEMA_VERSION = "1.0.0"


class ExecutiveMemoCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    executive_summary: str = Field(min_length=1, max_length=5000)
    key_recommendations: list[str] = Field(min_length=1)
    source_ids: list[str] = Field(min_length=1)
    word_cap: int = Field(default=500, ge=50, le=2000)
    watermark_text: str = Field(default="DRAFT - CONFIDENTIAL", max_length=100)
    draft_locked: bool = Field(default=False)


class ExecutiveMemoUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)
    draft_locked: Optional[bool] = Field(default=None)


class ExecutiveMemoBuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    executive_summary: str = Field(min_length=1, max_length=5000)
    key_recommendations: list[str] = Field(min_length=1)
    source_ids: list[str] = Field(min_length=1)
    word_cap: int = Field(default=500, ge=50, le=2000)
    watermark_text: str = Field(default="DRAFT - CONFIDENTIAL", max_length=100)
    previous_draft: Optional[str] = Field(default=None, max_length=20000)


class ExecutiveMemoBuildResponse(BaseModel):
    run_id: str
    tenant_id: str
    pyramid_markdown: str
    word_count: int
    citation_density: float
    capped: bool
    redline_diff: str
    memo_sha256: str


class ExecutiveMemoRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    title: str
    word_count: int
    citation_density: float
    watermark_text: str
    draft_locked: bool
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class ExecutiveMemoListResponse(BaseModel):
    items: list[ExecutiveMemoRunResponse]
    total: int
    limit: int
    offset: int
