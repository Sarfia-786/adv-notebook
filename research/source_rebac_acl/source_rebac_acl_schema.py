"""Pydantic v2 schemas for R41-F64: Granular R22 ReBAC Source-Level & Notebook Permissions."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F64"
TABLE_NAME = "adv_notebook_source_rebac_acl_f64"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/granular-r22-rebac-source-level-notebook-permissions"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f64"
SCHEMA_VERSION = "1.0.0"


class SourceAclChunk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1, max_length=128)
    chunk_id: str = Field(min_length=1, max_length=128)
    text: str
    required_role: str = Field(default="viewer", min_length=1, max_length=32)
    redact_if_denied: bool = True


class SourceAclCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notebook_id: str = Field(default="nb-default", min_length=1, max_length=128)
    policy_name: str = Field(
        default="default-rebac-policy", min_length=1, max_length=200
    )
    caller_role: str = Field(default="viewer", min_length=1, max_length=32)
    caller_source_roles: dict[str, str] = Field(default_factory=dict)
    chunks: list[SourceAclChunk] = Field(default_factory=list)


class SourceAclUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    policy_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    caller_role: Optional[str] = Field(default=None, min_length=1, max_length=32)
    caller_source_roles: Optional[dict[str, str]] = None


class SourceAclFilterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    caller_role: str = "viewer"
    caller_source_roles: dict[str, str] = Field(default_factory=dict)
    chunks: list[SourceAclChunk] = Field(min_length=1)


class SourceAclFilteredChunk(BaseModel):
    source_id: str
    chunk_id: str
    text: str
    required_role: str
    effective_role: str
    redacted: bool = False


class SourceAclFilterResponse(BaseModel):
    run_id: str
    tenant_id: str
    caller_role: str
    allowed_chunks: list[SourceAclFilteredChunk]
    redacted_placeholders: list[SourceAclFilteredChunk]
    allowed_source_ids: list[str]
    denied_source_ids: list[str]
    redacted_count: int
    decision_sha256: str


class SourceAclRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    notebook_id: str
    policy_name: str
    caller_role: str
    caller_source_roles: dict[str, str]
    allowed_source_ids: list[str]
    denied_source_ids: list[str]
    redacted_count: int
    decision_sha256: str
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class SourceAclListResponse(BaseModel):
    items: list[SourceAclRunResponse]
    total: int
    limit: int
    offset: int
