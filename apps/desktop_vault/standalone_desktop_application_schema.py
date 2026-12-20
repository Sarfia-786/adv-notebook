"""Pydantic v2 contract schemas for R41-F39 (Standalone Desktop Application)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F39"
CONTRACT_VERSION = "contracts.desktop.shell.v1"
TABLE_NAME = "adv_notebook_desktop_sync_state_f39"
CANONICAL_ROUTE = "/api/v2/adv_notebook/standalone-desktop-application"
ALIAS_ROUTE = "/api/v2/adv_notebook/desktop-vault"
EVENT_TYPE = "com.strataiq.r41.standalone_desktop_application.v1"

OsPlatform = Literal["windows", "macos", "linux"]
DesktopOpType = Literal["index", "update", "delete"]
DesktopSyncStatus = Literal["synced", "offline", "conflict"]


class DesktopPendingOp(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op_id: str = Field(min_length=1, max_length=64)
    vault_path: str = Field(min_length=1, max_length=256)
    op_type: DesktopOpType
    local_seq: int = Field(ge=1)


class DesktopVaultCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=2, max_length=120)
    os_platform: OsPlatform = "macos"
    last_seq: int = Field(default=0, ge=0)
    air_gapped_mode: bool = True
    keychain_backed: bool = True
    cold_launch_ms: float = Field(default=920.0, gt=0.0, le=10000.0)
    idle_ram_mb: float = Field(default=132.0, gt=0.0, le=4096.0)
    pending_ops: list[DesktopPendingOp] = Field(min_length=1, max_length=200)


class DesktopVaultUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    add_ops: list[DesktopPendingOp] = Field(default_factory=list)
    air_gapped_mode: Optional[bool] = None
    status_override: Optional[DesktopSyncStatus] = None


class DesktopVaultRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    device_id: str
    os_platform: str
    last_seq: int
    next_seq: int
    pending_ops_count: int
    conflicts_resolved: int = 0
    merged_state: list[dict[str, Any]] = Field(default_factory=list)
    air_gapped_mode: bool
    keychain_backed: bool
    cold_launch_ms: float
    idle_ram_mb: float
    desktop_sla_met: bool
    vault_sync_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class DesktopVaultListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[DesktopVaultRunResponse]
    total: int
    degraded: bool = False
