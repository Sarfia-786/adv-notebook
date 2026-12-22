"""Pydantic v2 schemas for R41-F58 (Interactive Mind-Map & Causal Concept Canvas)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F58"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_mind_map_canvas_f58"
CANONICAL_ROUTE = "/api/v2/adv_notebook/interactive-mind-map-causal-concept-canvas"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f58"
EVENT_TYPE = "com.strataiq.r41.interactive_mind_map_causal_concept_canvas.v1"

CanvasStatus = Literal["draft", "active", "archived"]


class ConceptNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=300)
    cluster: str = Field(default="general", min_length=1, max_length=128)
    required_role: str = Field(default="viewer", min_length=1, max_length=32)
    source_ids: list[str] = Field(default_factory=list, max_length=100)


class CausalEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1, max_length=128)
    target_id: str = Field(min_length=1, max_length=128)
    relation: str = Field(default="causes", min_length=1, max_length=64)
    weight: float = Field(default=1.0, ge=0.0, le=1.0)


class PositionedConceptNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=300)
    cluster: str = Field(min_length=1, max_length=128)
    required_role: str = Field(min_length=1, max_length=32)
    source_ids: list[str] = Field(default_factory=list)
    x: float
    y: float


class MindMapCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=2, max_length=160)
    caller_role: str = Field(default="viewer", min_length=1, max_length=32)
    zoom_level: int = Field(default=1, ge=1, le=5)
    nodes: list[ConceptNode] = Field(default_factory=list, max_length=500)
    edges: list[CausalEdge] = Field(default_factory=list, max_length=1000)


class MindMapUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=2, max_length=160)
    caller_role: str | None = Field(default=None, min_length=1, max_length=32)
    zoom_level: int | None = Field(default=None, ge=1, le=5)
    nodes: list[ConceptNode] | None = Field(default=None, max_length=500)
    edges: list[CausalEdge] | None = Field(default=None, max_length=1000)
    status_override: CanvasStatus | None = None


class MindMapLayoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    caller_role: str = Field(default="viewer", min_length=1, max_length=32)
    zoom_level: int = Field(default=1, ge=1, le=5)
    nodes: list[ConceptNode] = Field(default_factory=list, max_length=500)
    edges: list[CausalEdge] = Field(default_factory=list, max_length=1000)


class MindMapLayoutResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    run_id: str
    tenant_id: str
    caller_role: str
    zoom_level: int
    nodes: list[PositionedConceptNode]
    edges: list[CausalEdge]
    denied_node_ids: list[str]
    denied_edge_count: int
    clusters: dict[str, dict[str, Any]]
    is_acyclic: bool
    cycle_nodes: list[str]
    topological_order: list[str]
    canvas_sha256: str


class MindMapRunResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    title: str
    caller_role: str
    zoom_level: int
    nodes: list[ConceptNode]
    edges: list[CausalEdge]
    positioned_nodes: list[PositionedConceptNode]
    denied_node_ids: list[str]
    denied_edge_count: int
    clusters: dict[str, dict[str, Any]]
    is_acyclic: bool
    cycle_nodes: list[str]
    topological_order: list[str]
    canvas_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class MindMapListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    items: list[MindMapRunResponse]
    total: int
    degraded: bool = False
