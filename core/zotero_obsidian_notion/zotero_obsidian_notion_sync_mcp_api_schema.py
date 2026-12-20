"""Versioned Pydantic v2 schemas for R41-F08 (Zotero/Obsidian/Notion Sync & MCP API)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from core.prod_kernel import SCHEMA_VERSION

FEATURE_ID = "R41-F08"
ENTITY_TABLE = "adv_notebook_core_f08_state_f08"
EVENT_TYPE = "com.strataiq.r41.zotero_obsidian_notion_sync_mcp_api.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/zotero-obsidian-notion-sync-mcp-api"
ALIAS_ROUTE = "/api/v2/adv_notebook/knowledge-sync"


class SyncItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_id: str = Field(..., min_length=1, max_length=128)
    title: str = Field(..., min_length=1, max_length=256)
    content_sha256: str = Field(..., min_length=64, max_length=64)
    tags: list[str] = Field(default_factory=list, max_length=32)


class KnowledgeSyncCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["internal.core.v1"] = "internal.core.v1"
    connector: Literal["zotero", "obsidian", "notion", "mcp"]
    abi_version: Literal["abi.v1", "abi.v2"] = "abi.v1"
    capabilities: list[
        Literal["read_notes", "write_notes", "sync_citations", "mcp_tools"]
    ] = Field(..., min_length=1, max_length=4)
    cpu_quota_ms: int = Field(default=500, ge=50, le=5000)
    memory_quota_mb: int = Field(default=128, ge=16, le=512)
    items: list[SyncItemInput] = Field(..., min_length=1, max_length=100)
    endpoint_url: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class KnowledgeSyncUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    items: Optional[list[SyncItemInput]] = Field(default=None, max_length=100)
    status_override: Optional[Literal["completed", "suspended", "archived"]] = None


class KnowledgeSyncRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    connector: str
    abi_version: str
    granted_capabilities: list[str]
    synced_item_count: int
    isolate_manifest_digest: str
    endpoint_url: Optional[str] = None
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class KnowledgeSyncListResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    tenant_id: str
    items: list[KnowledgeSyncRunResponse]
    total: int
