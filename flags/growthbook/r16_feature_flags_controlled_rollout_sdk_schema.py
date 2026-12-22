"""Versioned Pydantic v2 schemas for R41-F25 (R16 Feature Flags & Controlled Rollout SDK)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F25"
CONTRACT_VERSION = "contracts.telemetry.otel.v1"
TABLE_NAME = "adv_notebook_experiment_assignments_f25"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r16-feature-flags-controlled-rollout-sdk"
ALIAS_ROUTE = "/api/v2/adv_notebook/feature-flags"
EVENT_TYPE = "com.strataiq.r41.r16_feature_flags_controlled_rollout_sdk.v1"


class FeatureFlagCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["contracts.telemetry.otel.v1", "internal.core.v1"] = (
        "contracts.telemetry.otel.v1"
    )
    flag_key: str = Field(..., min_length=1, max_length=120)
    subject_key: str = Field(..., min_length=1, max_length=120)
    rollout_pct: float = Field(default=50.0, ge=0.0, le=100.0)
    variants: list[str] = Field(
        default_factory=lambda: ["control", "treatment"],
        min_length=2,
        max_length=10,
    )
    kill_switch: bool = False
    environment: Literal["dev", "staging", "prod"] = "prod"
    metadata: dict[str, Any] = Field(default_factory=dict)


class FeatureFlagUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    rollout_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    kill_switch: Optional[bool] = None
    status_override: Optional[Literal["active", "paused", "killed"]] = None


class FeatureFlagEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    flag_key: str = Field(..., min_length=1, max_length=120)
    subject_key: str = Field(..., min_length=1, max_length=120)
    rollout_pct: float = Field(default=50.0, ge=0.0, le=100.0)
    variants: list[str] = Field(
        default_factory=lambda: ["control", "treatment"],
        min_length=2,
        max_length=10,
    )
    kill_switch: bool = False
    environment: Literal["dev", "staging", "prod"] = "prod"
    attributes: dict[str, Any] = Field(default_factory=dict)


class FeatureFlagEvaluateResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    tenant_id: str
    flag_key: str
    subject_key: str
    environment: str
    rollout_pct: float
    kill_switch: bool
    enabled: bool
    assigned_variant: str
    bucket_bps: int
    threshold_bps: int
    decision_reason: str
    attributes_echo: dict[str, Any] = Field(default_factory=dict)
    stateless: bool = True
    evaluation_latency_ms: float


class FeatureFlagRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    flag_key: str
    subject_key: str
    environment: str
    rollout_pct: float
    variants: list[str]
    kill_switch: bool
    enabled: bool
    assigned_variant: str
    bucket_bps: int
    threshold_bps: int
    decision_reason: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class FeatureFlagListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    tenant_id: str
    items: list[FeatureFlagRunResponse]
    total: int
