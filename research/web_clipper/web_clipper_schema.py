"""Pydantic v2 schemas for R41-F56: One-Click Browser Clipper & Deep-Web Research Harvester."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F56"
TABLE_NAME = "adv_notebook_web_clipper_f56"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/one-click-browser-clipper-deep-web-research-harvester"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f56"
SCHEMA_VERSION = "1.0.0"


class WebClipperCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_url: str = Field(min_length=8, max_length=2048)
    page_title: str = Field(min_length=1, max_length=300)
    raw_html: str = Field(default="", max_length=200000)
    user_session_only: bool = Field(default=True)
    spa_headless_fallback: bool = Field(default=True)
    notebook_id: str = Field(default="nb-default", min_length=1, max_length=128)


class WebClipperUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    page_title: Optional[str] = Field(default=None, min_length=1, max_length=300)


class WebClipActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_url: str = Field(min_length=8, max_length=2048)
    raw_html: str = Field(min_length=1, max_length=200000)
    strip_noise: bool = Field(default=True)
    user_session_only: bool = Field(default=True)


class WebClipActionResponse(BaseModel):
    run_id: str
    tenant_id: str
    source_url: str
    clean_markdown: str
    citation_anchor: str
    word_count: int
    stripped_blocks: int
    spa_fallback_recommended: bool
    user_session_only: bool
    content_sha256: str


class WebClipperRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    source_url: str
    page_title: str
    notebook_id: str
    clean_markdown: str
    citation_anchor: str
    word_count: int
    spa_fallback_recommended: bool
    user_session_only: bool
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class WebClipperListResponse(BaseModel):
    items: list[WebClipperRunResponse]
    total: int
    limit: int
    offset: int
