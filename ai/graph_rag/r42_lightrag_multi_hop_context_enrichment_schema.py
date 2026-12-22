"""Pydantic v2 contract schemas for R41-F28 (R42 LightRAG Multi-Hop Context Enrichment)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F28"
CONTRACT_VERSION = "contracts.rag.graph.http.v1"
TABLE_NAME = "adv_notebook_graph_sync_entities_f28"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r42-lightrag-multi-hop-context-enrichment"
ALIAS_ROUTE = "/api/v2/adv_notebook/lightrag-multihop"
EVENT_TYPE = "com.strataiq.r41.r42_lightrag_multi_hop_context_enrichment.v1"

EnrichmentStatus = Literal["enriched", "stale", "archived"]


class GraphEdgeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_entity: str = Field(min_length=1, max_length=120)
    target_entity: str = Field(min_length=1, max_length=120)
    relation: str = Field(min_length=1, max_length=64)
    weight: float = Field(default=1.0, gt=0.0, le=10.0)


class LightRagCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph_name: str = Field(min_length=1, max_length=120)
    seed_entity: str = Field(min_length=1, max_length=120)
    max_hops: int = Field(default=2, ge=1, le=4)
    enforce_dag: bool = True
    edges: list[GraphEdgeInput] = Field(min_length=1, max_length=256)


class LightRagUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    add_edges: list[GraphEdgeInput] = Field(default_factory=list)
    max_hops: Optional[int] = Field(default=None, ge=1, le=4)
    status_override: Optional[Literal["enriched", "stale", "archived"]] = None


class LightRagQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed_entity: Optional[str] = Field(default=None, min_length=1, max_length=120)
    max_hops: int = Field(default=2, ge=1, le=4)


class LightRagQueryResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    run_id: str
    seed_entity: str
    max_hops: int
    reachable_entities: list[str]
    hop_distances: dict[str, int]
    hop_scores: dict[str, float]
    paths: dict[str, list[str]]


class LightRagRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    graph_name: str
    seed_entity: str
    max_hops: int
    enforce_dag: bool
    reachable_entities: list[str]
    hop_distances: dict[str, int]
    hop_scores: dict[str, float] = Field(default_factory=dict)
    hop_count: int
    edge_count: int
    graph_digest_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class LightRagListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[LightRagRunResponse]
    total: int
    degraded: bool = False
