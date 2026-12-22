"""Pydantic v2 schemas for R41-F73: Production Research-Notebook MCP Server for Agents."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F73"
TABLE_NAME = "adv_notebook_research_mcp_server_f73"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/production-research-notebook-mcp-server-for-agents"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f73"
SCHEMA_VERSION = "1.0.0"

DEFAULT_SCOPES: tuple[str, ...] = (
    "notebook:read",
    "citations:read",
    "brief:export",
)


class McpServerCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    server_name: str = Field(min_length=1, max_length=200)
    notebook_id: str = Field(default="nb-default", min_length=1, max_length=128)
    allowed_scopes: list[str] = Field(default_factory=lambda: list(DEFAULT_SCOPES))
    description: str = Field(default="", max_length=1000)


class McpServerUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    server_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    allowed_scopes: Optional[list[str]] = None


class McpToolInvokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)
    granted_scopes: list[str] = Field(default_factory=list)


class McpToolInvokeResponse(BaseModel):
    jsonrpc: str = "2.0"
    run_id: str
    tenant_id: str
    tool_name: str
    allowed: bool
    denied_reason: Optional[str] = None
    result_payload: dict[str, Any] = Field(default_factory=dict)
    invocation_sha256: str


class McpServerRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    server_name: str
    notebook_id: str
    allowed_scopes: list[str]
    tool_count: int
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class McpServerListResponse(BaseModel):
    items: list[McpServerRunResponse]
    total: int
    limit: int
    offset: int
