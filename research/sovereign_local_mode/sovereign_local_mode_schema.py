"""Pydantic v2 schemas for R41-F68: Sovereign Air-Gapped & Open-Weight Local Mode (R38)."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F68"
TABLE_NAME = "adv_notebook_sovereign_local_mode_f68"
CANONICAL_ROUTE = "/api/v2/adv_notebook/sovereign-air-gapped-open-weight-local-mode"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f68"
SCHEMA_VERSION = "1.0.0"


class SovereignLocalCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    model_name: str = Field(min_length=1, max_length=200)
    weight_license: str = Field(min_length=1, max_length=100)
    configured_endpoints: list[str] = Field(default_factory=list)
    context_tokens: int = Field(default=32768, ge=1024)


class SovereignLocalUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)


class SovereignAuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_name: str = Field(min_length=1, max_length=200)
    weight_license: str = Field(min_length=1, max_length=100)
    configured_endpoints: list[str] = Field(default_factory=list)
    context_tokens: int = Field(default=32768, ge=1024)


class SovereignAuditResponse(BaseModel):
    run_id: str
    tenant_id: str
    model_name: str
    weight_license: str
    license_approved: bool
    license_quarantined: bool
    airgap_compliant: bool
    blocked_egress_endpoints: list[str]
    allowed_local_endpoints: list[str]
    context_tokens: int
    graphrag_chunking_required: bool
    policy_sha256: str


class SovereignLocalRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    title: str
    model_name: str
    weight_license: str
    license_approved: bool
    airgap_compliant: bool
    blocked_egress_endpoints: list[str]
    context_tokens: int
    graphrag_chunking_required: bool
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class SovereignLocalListResponse(BaseModel):
    items: list[SovereignLocalRunResponse]
    total: int
    limit: int
    offset: int
