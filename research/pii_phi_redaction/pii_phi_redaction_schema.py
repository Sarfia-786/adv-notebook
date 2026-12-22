"""Pydantic v2 schemas for R41-F70: Automated PII/PHI Redaction Before Cloud Synthesis."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F70"
TABLE_NAME = "adv_notebook_pii_phi_redaction_f70"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/automated-pii-phi-redaction-before-cloud-synthesis"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f70"
SCHEMA_VERSION = "1.0.0"


class PiiRedactionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_name: str = Field(min_length=1, max_length=200)
    compliance_standard: str = Field(
        default="HIPAA_SAFE_HARBOR",
        pattern="^(HIPAA_SAFE_HARBOR|GDPR_MINIMIZATION|SOC2_STRICT)$",
    )
    sample_text: str = Field(min_length=1, max_length=200000)
    reversible_token_map: bool = Field(default=True)


class PiiRedactionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    policy_name: Optional[str] = Field(default=None, min_length=1, max_length=200)


class PiiRedactionActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw_text: str = Field(min_length=1, max_length=200000)
    compliance_standard: str = Field(
        default="HIPAA_SAFE_HARBOR",
        pattern="^(HIPAA_SAFE_HARBOR|GDPR_MINIMIZATION|SOC2_STRICT)$",
    )
    reversible_token_map: bool = Field(default=True)


class PiiRedactionActionResponse(BaseModel):
    run_id: str
    tenant_id: str
    redacted_text: str
    entity_counts: dict[str, int]
    total_redacted: int
    token_map_hashes: dict[str, str]
    safe_for_cloud: bool
    redaction_sha256: str


class PiiRedactionRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    policy_name: str
    compliance_standard: str
    total_redacted: int
    safe_for_cloud: bool
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class PiiRedactionListResponse(BaseModel):
    items: list[PiiRedactionRunResponse]
    total: int
    limit: int
    offset: int
