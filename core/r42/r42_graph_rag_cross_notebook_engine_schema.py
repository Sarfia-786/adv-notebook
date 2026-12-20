"""Versioned Pydantic v2 schemas for R41-F01 (R42 Graph RAG Cross-Notebook Engine)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from core.prod_kernel import SCHEMA_VERSION

FEATURE_ID = "R41-F01"
ENTITY_TABLE = "adv_notebook_core_f01_state_f01"
EVENT_TYPE = "com.strataiq.r41.r42_graph_rag_cross_notebook_engine.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r42-graph-rag-cross-notebook-engine"
ALIAS_ROUTE = "/api/v2/adv_notebook/graph-rag"

MAX_DAG_NODES = 64
MAX_DAG_DEPTH = 16


class GraphDagNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str = Field(..., min_length=1, max_length=64)
    operation: Literal["retrieve", "merge", "rank", "synthesize", "verify"]
    depends_on: list[str] = Field(default_factory=list, max_length=16)
    notebook_ids: list[str] = Field(default_factory=list, max_length=32)


class GraphRagCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["internal.core.v1"] = SCHEMA_VERSION  # type: ignore[assignment]
    query: str = Field(..., min_length=1, max_length=4000)
    notebook_ids: list[str] = Field(..., min_length=1, max_length=32)
    dag_nodes: list[GraphDagNode] = Field(
        default_factory=list, max_length=MAX_DAG_NODES
    )
    max_hops: int = Field(default=3, ge=1, le=8)
    top_k: int = Field(default=10, ge=1, le=100)
    callback_url: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    source_snippets: list[dict[str, str]] = Field(default_factory=list, max_length=200)


class GraphRagUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    query: Optional[str] = Field(default=None, min_length=1, max_length=4000)
    dag_nodes: Optional[list[GraphDagNode]] = Field(
        default=None, max_length=MAX_DAG_NODES
    )
    status_override: Optional[Literal["completed", "archived"]] = None


class GraphRagRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    query: str
    notebook_ids: list[str]
    topological_order: list[str]
    dag_depth: int
    matched_source_count: int
    graph_digest: str
    executed_steps: list[dict[str, Any]] = Field(default_factory=list)
    synthesized_answer: str = ""
    callback_url: Optional[str] = None
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class GraphRagListResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    tenant_id: str
    items: list[GraphRagRunResponse]
    total: int
