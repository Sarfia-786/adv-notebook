"""Pydantic v2 contract schemas for R41-F44 (Cross-Notebook Federated Synthesis & Meta-Workspaces)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F44"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_meta_workspaces_f44"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/cross-notebook-federated-synthesis-meta-workspaces"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/meta-workspace"
EVENT_TYPE = "com.strataiq.r41.cross_notebook_federated_synthesis_meta_workspaces.v1"

MetaWorkspaceStatus = Literal["synthesized", "stale", "archived"]


class MetaWorkspaceCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_name: str = Field(min_length=2, max_length=120)
    notebook_ids: list[str] = Field(min_length=2, max_length=50)
    actor_acl_scopes: list[str] = Field(min_length=1, max_length=32)
    required_acl_scopes: list[str] = Field(min_length=1, max_length=32)
    synthesis_query: str = Field(min_length=3, max_length=1000)
    query_latency_ms: float = Field(default=640.0, gt=0.0, le=30000.0)


class MetaWorkspaceUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    notebook_ids: Optional[list[str]] = Field(default=None, min_length=2, max_length=50)
    status_override: Optional[MetaWorkspaceStatus] = None


class MetaWorkspaceRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    workspace_name: str
    notebook_ids: list[str]
    effective_acl_scopes: list[str]
    synthesis_query: str
    query_latency_ms: float
    latency_sla_met: bool
    federation_graph_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class MetaWorkspaceListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[MetaWorkspaceRunResponse]
    total: int
    degraded: bool = False


class NotebookShardSnippet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notebook_id: str = Field(min_length=1)
    required_role: str = "viewer"
    snippet_id: str = Field(min_length=1)
    text: str
    score: float = Field(ge=0.0, le=1.0)


class FederatedSynthesizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1)
    caller_notebook_roles: dict[str, str] = Field(default_factory=dict)
    snippets: list[NotebookShardSnippet] = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)


class FederatedSynthesizeResponse(BaseModel):
    run_id: str
    tenant_id: str
    authorized_notebook_ids: list[str]
    denied_notebook_ids: list[str]
    synthesized_citations: list[dict[str, Any]]
    synthesis_sha256: str
