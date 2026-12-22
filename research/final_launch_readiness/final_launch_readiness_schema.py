"""Pydantic v2 schemas for R41-F80: Final Master Launch Readiness, Verification & GTM Gate."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F80"
TABLE_NAME = "adv_notebook_final_launch_readiness_f80"
CANONICAL_ROUTE = "/api/v2/adv_notebook/final-launch-readiness-verification-gate"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f80"
SCHEMA_VERSION = "1.0.0"


class LaunchGateCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gate_name: str = Field(min_length=1, max_length=128)
    passed: bool
    critical: bool = True
    evidence: str = Field(default="", max_length=2000)


class LaunchReadinessCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    release_version: str = Field(min_length=1, max_length=64)
    completed_feature_count: int = Field(ge=0, le=80)
    gates: list[LaunchGateCheck] = Field(default_factory=list)


class LaunchReadinessUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    release_version: Optional[str] = Field(default=None, min_length=1, max_length=64)


class LaunchReadinessEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    release_version: str = Field(min_length=1, max_length=64)
    completed_feature_count: int = Field(ge=0, le=80)
    gates: list[LaunchGateCheck] = Field(min_length=1)


class LaunchReadinessEvaluateResponse(BaseModel):
    run_id: str
    tenant_id: str
    release_version: str
    completed_feature_count: int
    completion_pct: float
    failed_critical_gates: list[str]
    launch_approved: bool
    readiness_sha256: str


class LaunchReadinessRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    release_version: str
    completed_feature_count: int
    completion_pct: float
    failed_critical_gates: list[str]
    launch_approved: bool
    gate_count: int
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class LaunchReadinessListResponse(BaseModel):
    items: list[LaunchReadinessRunResponse]
    total: int
    limit: int
    offset: int
