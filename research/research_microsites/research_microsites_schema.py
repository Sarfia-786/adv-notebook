"""Pydantic v2 schemas for R41-F65: Client-Facing Branded Read-Only Research Microsites."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F65"
TABLE_NAME = "adv_notebook_research_microsites_f65"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/client-facing-branded-read-only-research-microsites"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f65"
SCHEMA_VERSION = "1.0.0"

AccessMode = Literal["sso", "password", "signed_link"]


class MicrositeSourceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=300)
    excerpt: str = Field(min_length=1, max_length=20000)
    public_opt_in: bool = False


class MicrositeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    brand_name: str = Field(default="Adv Notebook", min_length=1, max_length=120)
    access_mode: AccessMode = "sso"
    sources: list[MicrositeSourceItem] = Field(default_factory=list)
    notebook_id: str = Field(default="nb-default", min_length=1, max_length=128)


class MicrositeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)
    brand_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    access_mode: Optional[AccessMode] = None


class MicrositePublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    brand_name: str = Field(default="Adv Notebook", min_length=1, max_length=120)
    access_mode: AccessMode = "sso"
    sources: list[MicrositeSourceItem] = Field(min_length=1)


class MicrositePublishResponse(BaseModel):
    run_id: str
    tenant_id: str
    title: str
    brand_name: str
    access_gate_mode: AccessMode
    rendered_html: str
    published_source_ids: list[str]
    excluded_private_source_ids: list[str]
    microsite_sha256: str


class MicrositeRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    title: str
    brand_name: str
    access_gate_mode: str
    notebook_id: str
    rendered_html: str
    published_source_ids: list[str]
    excluded_private_source_ids: list[str]
    microsite_sha256: str
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class MicrositeListResponse(BaseModel):
    items: list[MicrositeRunResponse]
    total: int
    limit: int
    offset: int
