"""Versioned Pydantic v2 schemas for R41-F10 (R38 Unified AI Router & DLP Guardrails)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F10"
ENTITY_TABLE = "adv_notebook_ai_routing_traces_f10"
EVENT_TYPE = "com.strataiq.r41.r38_unified_ai_router_dlp_guardrails.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r38-unified-ai-router-dlp-guardrails"
ALIAS_ROUTE = "/api/v2/adv_notebook/ai-router"
CONTRACT_VERSION = "contracts.ai.router.openai.v1"


class CandidateModelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(..., min_length=1, max_length=64)
    model_id: str = Field(..., min_length=1, max_length=128)
    cost_per_1k_usd: float = Field(..., gt=0.0, le=100.0)
    p95_latency_ms: float = Field(..., gt=0.0, le=60000.0)
    quality_score: float = Field(..., ge=0.0, le=1.0)


class AiRouterCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["contracts.ai.router.openai.v1", "internal.core.v1"] = (
        "contracts.ai.router.openai.v1"
    )
    prompt_text: str = Field(..., min_length=1, max_length=16000)
    candidates: list[CandidateModelInput] = Field(..., min_length=1, max_length=16)
    dlp_mode: Literal["redact", "block", "audit"] = "redact"
    max_cost_per_1k_usd: float = Field(default=10.0, gt=0.0)
    max_latency_ms: float = Field(default=5000.0, gt=0.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class AiRouterUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    dlp_mode: Optional[Literal["redact", "block", "audit"]] = None
    status_override: Optional[Literal["completed", "blocked", "archived"]] = None


class AiRouterRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    selected_provider: str
    selected_model_id: str
    pareto_score: float
    dlp_findings_count: int
    dlp_action_taken: str
    sanitized_prompt_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class AiRouterListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    tenant_id: str
    items: list[AiRouterRunResponse]
    total: int


class AiRouteCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str = Field(..., min_length=1, max_length=128)
    cost_per_1k_tokens: float = Field(..., ge=0.0, le=1000.0)
    latency_ms: float = Field(..., ge=0.0, le=60000.0)
    quality_score: float = Field(..., ge=0.0, le=1.0)
    region: str = Field(default="us-east", min_length=1, max_length=64)


class AiRouteEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_text: str = Field(..., min_length=1, max_length=32000)
    candidates: list[AiRouteCandidate] = Field(..., min_length=1, max_length=32)
    redact_pii: bool = True
    block_on_secret: bool = True
    max_latency_ms: Optional[float] = Field(default=None, gt=0.0)
    max_cost_per_1k: Optional[float] = Field(default=None, gt=0.0)


class AiRouteEvaluateResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    run_id: str
    tenant_id: str
    blocked: bool
    dlp_findings: list[dict[str, str]]
    sanitized_prompt: str
    selected_model_id: Optional[str] = None
    pareto_frontier: list[str]
    decision_sha256: str
