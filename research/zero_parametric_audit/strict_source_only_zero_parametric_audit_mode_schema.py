"""Pydantic v2 schemas for R41-F48 (Strict "Source-Only Zero-Parametric" Audit Mode)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F48"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_zero_parametric_audit_f48"
CANONICAL_ROUTE = "/api/v2/adv_notebook/strict-source-only-zero-parametric-audit-mode"
ALIAS_ROUTE = "/api/v2/adv_notebook/zero-parametric-audit"
EVENT_TYPE = "com.strataiq.r41.strict_source_only_zero_parametric_audit_mode.v1"

AuditStatus = Literal["verified", "abstained", "flagged"]


class AuditSentence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sentence_id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=3, max_length=2000)
    source_chunk_ids: list[str] = Field(default_factory=list, max_length=20)
    abstained: bool = False


class ZeroParametricAuditCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brief_id: str = Field(min_length=2, max_length=120)
    strict_lock: bool = True
    sentences: list[AuditSentence] = Field(min_length=1, max_length=200)
    source_chunks: dict[str, str] = Field(default_factory=dict)


class ZeroParametricAuditUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[AuditStatus] = None


class ZeroParametricAuditRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    brief_id: str
    strict_lock: bool
    sentence_count: int
    grounded_count: int
    abstained_count: int
    ungrounded_rate_pct: float
    hallucination_sla_met: bool
    audit_trail_sha256: str
    flagged_sentence_ids: list[str] = Field(default_factory=list)
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class ZeroParametricAuditListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[ZeroParametricAuditRunResponse]
    total: int
    degraded: bool = False
