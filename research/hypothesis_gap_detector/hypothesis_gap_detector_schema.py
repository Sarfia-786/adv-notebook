"""Pydantic v2 schemas for R41-F76: Cross-Domain Hypothesis & Literature-Gap Detector (R42)."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F76"
TABLE_NAME = "adv_notebook_hypothesis_gap_detector_f76"
CANONICAL_ROUTE = "/api/v2/adv_notebook/cross-domain-hypothesis-literature-gap-detector"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f76"
SCHEMA_VERSION = "1.0.0"


class CitationEdgeItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_concept: str = Field(min_length=1, max_length=120)
    target_concept: str = Field(min_length=1, max_length=120)
    domain: str = Field(min_length=1, max_length=80)
    citation_id: str = Field(min_length=1, max_length=120)
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)


class HypothesisGapCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    corpus_name: str = Field(min_length=1, max_length=200)
    edges: list[CitationEdgeItem] = Field(min_length=1)
    min_confidence: float = Field(default=0.75, ge=0.0, le=1.0)


class HypothesisGapUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)


class HypothesisDiscoverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edges: list[CitationEdgeItem] = Field(min_length=1)
    min_confidence: float = Field(default=0.75, ge=0.0, le=1.0)


class HypothesisBridgeLink(BaseModel):
    concept_a: str
    bridge_concept: str
    concept_c: str
    domain_a: str
    domain_c: str
    citations: list[str]
    combined_confidence: float


class HypothesisDiscoverResponse(BaseModel):
    run_id: str
    tenant_id: str
    bridge_hypotheses: list[HypothesisBridgeLink]
    novel_link_count: int
    discovery_sha256: str


class HypothesisGapRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    corpus_name: str
    novel_link_count: int
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class HypothesisGapListResponse(BaseModel):
    items: list[HypothesisGapRunResponse]
    total: int
    limit: int
    offset: int
