"""Pydantic v2 schemas for R41-F75: R16 Synthesis Prompt, Chunking & Citation-Mode Evals."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F75"
TABLE_NAME = "adv_notebook_synthesis_evals_f75"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/r16-synthesis-prompt-chunking-citation-mode-evals"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f75"
SCHEMA_VERSION = "1.0.0"


class EvalVariantMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variant_id: str = Field(min_length=1, max_length=128)
    citation_precision: float = Field(ge=0.0, le=1.0)
    hallucination_rate: float = Field(ge=0.0, le=1.0)
    latency_ms: float = Field(ge=0.0)


class SynthesisEvalCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    baseline: EvalVariantMetrics
    candidate: EvalVariantMetrics
    max_hallucination_regression: float = Field(default=0.01, ge=0.0, le=1.0)
    citation_mode: str = Field(
        default="inline", pattern="^(inline|footnote|endnote|none)$"
    )
    chunk_strategy: str = Field(default="semantic", min_length=1, max_length=128)


class SynthesisEvalUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)


class SynthesisEvalRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline: EvalVariantMetrics
    candidate: EvalVariantMetrics
    max_hallucination_regression: float = Field(default=0.01, ge=0.0, le=1.0)


class SynthesisEvalRunResponseAction(BaseModel):
    run_id: str
    tenant_id: str
    baseline_variant_id: str
    candidate_variant_id: str
    precision_delta: float
    hallucination_delta: float
    latency_delta_ms: float
    promote_candidate: bool
    blocking_reasons: list[str]
    eval_sha256: str


class SynthesisEvalRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    title: str
    citation_mode: str
    chunk_strategy: str
    baseline_variant_id: str
    candidate_variant_id: str
    precision_delta: float
    hallucination_delta: float
    latency_delta_ms: float
    promote_candidate: bool
    blocking_reasons: list[str]
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class SynthesisEvalListResponse(BaseModel):
    items: list[SynthesisEvalRunResponse]
    total: int
    limit: int
    offset: int
