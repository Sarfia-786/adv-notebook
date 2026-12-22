"""Versioned Pydantic v2 schemas for R41-F15 (Automated Contract, Load & Regression CI Suite)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F15"
ENTITY_TABLE = "adv_notebook_ci_quality_snapshots_f15"
EVENT_TYPE = "com.strataiq.r41.automated_contract_load_regression_ci_suite.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/automated-contract-load-regression-ci-suite"
ALIAS_ROUTE = "/api/v2/adv_notebook/ci-quality"
CONTRACT_VERSION = "internal.core.v1"


class ContractCheckInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suite_name: str = Field(..., min_length=1, max_length=128)
    passed: int = Field(..., ge=0)
    failed: int = Field(..., ge=0)
    skipped: int = Field(..., ge=0)
    p95_latency_ms: float = Field(..., ge=0.0, le=600000.0)
    schema_drift_detected: bool = False


class CiQualityCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["internal.core.v1"] = "internal.core.v1"
    commit_sha: str = Field(..., min_length=7, max_length=64)
    branch: str = Field(..., min_length=1, max_length=128)
    checks: list[ContractCheckInput] = Field(..., min_length=1, max_length=64)
    max_p95_latency_ms: float = Field(default=500.0, gt=0.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CiQualityUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    status_override: Optional[Literal["passed", "failed", "waived"]] = None
    notes: Optional[str] = Field(default=None, max_length=1000)


class CiQualityRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    commit_sha: str
    branch: str
    total_passed: int
    total_failed: int
    total_skipped: int
    gate_passed: bool
    failure_reasons: list[str]
    snapshot_digest: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class CiQualityListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    tenant_id: str
    items: list[CiQualityRunResponse]
    total: int
