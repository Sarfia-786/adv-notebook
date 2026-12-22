"""Versioned Pydantic v2 schemas for R41-F14 (R24 Hybrid Lexical-Vector Search Adapter)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F14"
ENTITY_TABLE = "adv_notebook_search_sync_checkpoints_f14"
EVENT_TYPE = "com.strataiq.r41.r24_hybrid_lexical_vector_search_adapter.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r24-hybrid-lexical-vector-search-adapter"
ALIAS_ROUTE = "/api/v2/adv_notebook/hybrid-search"
CONTRACT_VERSION = "contracts.search.hybrid.http.v1"


class HybridCandidateDoc(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: str = Field(..., min_length=1, max_length=128)
    title: str = Field(..., min_length=1, max_length=256)
    bm25_score: float = Field(default=0.0, ge=0.0, le=1000.0)
    vector_cosine: float = Field(default=0.0, ge=-1.0, le=1.0)
    document_text: Optional[str] = Field(default=None, max_length=20000)


class HybridSearchCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["contracts.search.hybrid.http.v1", "internal.core.v1"] = (
        "contracts.search.hybrid.http.v1"
    )
    query: str = Field(..., min_length=1, max_length=2000)
    candidates: list[HybridCandidateDoc] = Field(..., min_length=1, max_length=200)
    rrf_k: int = Field(default=60, ge=1, le=200)
    top_k: int = Field(default=10, ge=1, le=100)
    metadata: dict[str, Any] = Field(default_factory=dict)


class HybridSearchQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., min_length=1, max_length=2000)
    candidates: list[HybridCandidateDoc] = Field(..., min_length=1, max_length=200)
    rrf_k: int = Field(default=60, ge=1, le=200)
    top_k: int = Field(default=10, ge=1, le=100)


class HybridSearchQueryResponse(BaseModel):
    schema_version: str = "contracts.search.hybrid.http.v1"
    tenant_id: str
    query: str
    rrf_k: int
    result_count: int
    ranked_results: list[dict[str, Any]]
    checkpoint_cursor: str
    latency_ms: float


class HybridSearchUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    checkpoint_cursor: str = Field(..., min_length=1, max_length=128)
    status_override: Optional[Literal["completed", "reindexing", "archived"]] = None


class HybridSearchRunResponse(BaseModel):
    schema_version: str = "contracts.search.hybrid.http.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    query: str
    rrf_k: int
    result_count: int
    ranked_results: list[dict[str, Any]]
    checkpoint_cursor: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class HybridSearchListResponse(BaseModel):
    schema_version: str = "contracts.search.hybrid.http.v1"
    tenant_id: str
    items: list[HybridSearchRunResponse]
    total: int
