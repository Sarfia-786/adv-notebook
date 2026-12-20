"""Pydantic v2 schemas for R41-F79: Open-Weight AI Model Research Matrix."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F79"
TABLE_NAME = "adv_notebook_open_weight_model_research_f79"
CANONICAL_ROUTE = "/api/v2/adv_notebook/open-weight-ai-model-research-matrix"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f79"
SCHEMA_VERSION = "1.0.0"


class OpenWeightModelCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_name: str = Field(min_length=1, max_length=200)
    deployment_tier: str = Field(
        default="balanced", pattern="^(budget|balanced|enterprise)$"
    )
    gpu_vram_gb: int = Field(default=48, ge=8, le=640)
    candidate_models: list[str] = Field(min_length=1)


class OpenWeightModelUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)


class OpenWeightSelectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deployment_tier: str = Field(
        default="balanced", pattern="^(budget|balanced|enterprise)$"
    )
    gpu_vram_gb: int = Field(default=48, ge=8, le=640)
    candidate_models: list[str] = Field(min_length=1)


class OpenWeightSelectResponse(BaseModel):
    run_id: str
    tenant_id: str
    deployment_tier: str
    approved_models: list[str]
    quarantined_models: list[str]
    estimated_vram_gb: int
    vram_fits: bool
    estimated_hourly_usd: float
    matrix_sha256: str


class OpenWeightModelRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    profile_name: str
    deployment_tier: str
    approved_count: int
    quarantined_count: int
    vram_fits: bool
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class OpenWeightModelListResponse(BaseModel):
    items: list[OpenWeightModelRunResponse]
    total: int
    limit: int
    offset: int
