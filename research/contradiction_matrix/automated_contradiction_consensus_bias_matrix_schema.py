"""Pydantic v2 schemas for R41-F47 (Automated Contradiction, Consensus & Bias Matrix)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F47"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_contradiction_matrix_f47"
CANONICAL_ROUTE = "/api/v2/adv_notebook/automated-contradiction-consensus-bias-matrix"
ALIAS_ROUTE = "/api/v2/adv_notebook/contradiction-matrix"
EVENT_TYPE = "com.strataiq.r41.automated_contradiction_consensus_bias_matrix.v1"

StanceType = Literal["supports", "contradicts", "neutral"]
MatrixStatus = Literal["analyzed", "reviewed", "archived"]


class ClaimEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1, max_length=64)
    source_id: str = Field(min_length=1, max_length=120)
    stance: StanceType
    cohort: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=3, max_length=1000)


class ContradictionMatrixCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=2, max_length=160)
    claims: list[ClaimEvidence] = Field(min_length=2, max_length=200)
    conflict_recall_pct: float = Field(default=91.5, ge=0.0, le=100.0)


class ContradictionMatrixUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    conflict_recall_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    status_override: Optional[MatrixStatus] = None


class ContradictionMatrixRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    topic: str
    supporting_count: int
    contradicting_count: int
    neutral_count: int
    distinct_sources: int
    conflict_detected: bool
    conflict_recall_pct: float
    recall_sla_met: bool
    matrix_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class ContradictionMatrixListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[ContradictionMatrixRunResponse]
    total: int
    degraded: bool = False
