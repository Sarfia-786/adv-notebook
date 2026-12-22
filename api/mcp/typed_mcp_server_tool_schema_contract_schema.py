"""Versioned Pydantic v2 schemas for R41-F12 (Typed MCP Server & Tool-Schema Contract)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F12"
ENTITY_TABLE = "adv_notebook_mcp_tool_invocations_f12"
EVENT_TYPE = "com.strataiq.r41.typed_mcp_server_tool_schema_contract.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/typed-mcp-server-tool-schema-contract"
ALIAS_ROUTE = "/api/v2/adv_notebook/mcp-gateway"
CONTRACT_VERSION = "contracts.mcp.gateway.v1"


class McpInvocationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["contracts.mcp.gateway.v1", "internal.core.v1"] = (
        "contracts.mcp.gateway.v1"
    )
    tool_name: str = Field(..., min_length=1, max_length=128)
    tool_schema: dict[str, Any] = Field(default_factory=dict)
    arguments: dict[str, Any] = Field(default_factory=dict)
    required_capability: str = Field(..., min_length=1, max_length=64)
    granted_capabilities: list[str] = Field(..., min_length=1, max_length=32)
    requires_human_approval: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class McpInvocationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    approval_decision: Literal["approved", "rejected"]
    reviewer_note: Optional[str] = Field(default=None, max_length=500)


class McpInvocationRunResponse(BaseModel):
    schema_version: str = "contracts.mcp.gateway.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    tool_name: str
    required_capability: str
    capability_verified: bool
    approval_state: str
    schema_digest: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class McpInvocationListResponse(BaseModel):
    schema_version: str = "contracts.mcp.gateway.v1"
    tenant_id: str
    items: list[McpInvocationRunResponse]
    total: int


class McpToolInvokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(..., min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)
    json_schema: dict[str, Any] = Field(default_factory=dict)
    granted_capabilities: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    requires_hitl: bool = False
    hitl_approved: bool = False


class McpToolInvokeResponse(BaseModel):
    run_id: str
    tenant_id: str
    tool_name: str
    allowed: bool
    status: str
    validation_errors: list[str] = Field(default_factory=list)
    missing_capabilities: list[str] = Field(default_factory=list)
    invocation_sha256: str
