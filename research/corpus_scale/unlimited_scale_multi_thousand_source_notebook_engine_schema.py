"""Pydantic v2 schemas for R41-F41 (Unlimited-Scale Multi-Thousand-Source Notebook Engine)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F41"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_unlimited_corpus_f41"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/unlimited-scale-multi-thousand-source-notebook-engine"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/unlimited-corpus"
EVENT_TYPE = "com.strataiq.r41.unlimited_scale_multi_thousand_source_notebook_engine.v1"

RoutingMode = Literal["r24_r42_hybrid", "r24_dense_bm25", "r42_lightrag_graph"]
CorpusStatus = Literal["indexed", "rebalancing", "archived"]


class UnlimitedCorpusCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notebook_id: str = Field(min_length=2, max_length=120)
    source_count: int = Field(ge=1, le=500000)
    total_corpus_mb: float = Field(gt=0.0, le=5000000.0)
    routing_mode: RoutingMode = "r24_r42_hybrid"
    shard_count: int = Field(default=8, ge=1, le=256)


class UnlimitedCorpusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    source_count: Optional[int] = Field(default=None, ge=1, le=500000)
    shard_count: Optional[int] = Field(default=None, ge=1, le=256)
    status_override: Optional[CorpusStatus] = None


class UnlimitedCorpusRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    notebook_id: str
    source_count: int
    total_corpus_mb: float
    routing_mode: str
    shard_count: int
    sources_per_shard: int
    scale_sla_met: bool
    shard_plan_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class UnlimitedCorpusListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[UnlimitedCorpusRunResponse]
    total: int
    degraded: bool = False


class CorpusDocumentItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: str
    title: str
    text: str
    vector_score: float = Field(default=0.0, ge=0.0, le=1.0)


class CorpusQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1)
    documents: list[CorpusDocumentItem] = Field(min_length=1)
    shard_size: int = Field(default=2, ge=1, le=500)
    top_k: int = Field(default=5, ge=1, le=100)
    rrf_k: int = Field(default=60, ge=1)


class CorpusQueryResponse(BaseModel):
    run_id: str
    tenant_id: str
    shard_count: int
    total_documents: int
    ranked_results: list[dict[str, Any]]
    query_sha256: str
