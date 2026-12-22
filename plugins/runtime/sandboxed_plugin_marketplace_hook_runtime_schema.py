"""Pydantic v2 contract schemas for R41-F32 (Sandboxed Plugin & Marketplace Hook Runtime)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F32"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_installed_extensions_f32"
CANONICAL_ROUTE = "/api/v2/adv_notebook/sandboxed-plugin-marketplace-hook-runtime"
ALIAS_ROUTE = "/api/v2/adv_notebook/plugin-runtime"
EVENT_TYPE = "com.strataiq.r41.sandboxed_plugin_marketplace_hook_runtime.v1"

PluginStatus = Literal["active", "suspended", "uninstalled"]


class PluginRuntimeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plugin_id: str = Field(min_length=2, max_length=120)
    plugin_version: str = Field(min_length=1, max_length=32)
    hook_event: Literal["on_ingest", "on_citation", "on_export", "on_query"] = (
        "on_export"
    )
    capabilities: list[str] = Field(min_length=1, max_length=16)
    cold_start_ms: float = Field(default=12.5, gt=0.0, le=5000.0)


class PluginRuntimeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    capabilities: Optional[list[str]] = Field(default=None, min_length=1, max_length=16)
    status_override: Optional[PluginStatus] = None


class PluginRuntimeRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    plugin_id: str
    plugin_version: str
    hook_event: str
    granted_capabilities: list[str]
    cold_start_ms: float
    cold_start_sla_met: bool
    manifest_signature_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class PluginRuntimeListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[PluginRuntimeRunResponse]
    total: int
    degraded: bool = False
