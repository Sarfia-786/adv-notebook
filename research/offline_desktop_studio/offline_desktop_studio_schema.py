"""Pydantic v2 schemas for R41-F77: Native Offline Desktop Studio (Tauri + Local Models)."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F77"
TABLE_NAME = "adv_notebook_offline_desktop_studio_f77"
CANONICAL_ROUTE = "/api/v2/adv_notebook/native-offline-desktop-studio"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f77"
SCHEMA_VERSION = "1.0.0"


class CrdtDeltaOp(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: str = Field(min_length=1, max_length=128)
    lamport_ts: int = Field(ge=1)
    node_id: str = Field(min_length=1, max_length=128)
    content_sha256: str = Field(min_length=1, max_length=128)


class OfflineDesktopCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vault_name: str = Field(min_length=1, max_length=300)
    local_model: str = Field(default="llama-3.2-3b-q4", min_length=1, max_length=128)
    vault_boot_ms: float = Field(default=120.0, ge=0.0)
    local_ops: list[CrdtDeltaOp] = Field(default_factory=list)
    remote_ops: list[CrdtDeltaOp] = Field(default_factory=list)


class OfflineDesktopUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    vault_name: Optional[str] = Field(default=None, min_length=1, max_length=300)


class OfflineSyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    local_ops: list[CrdtDeltaOp] = Field(default_factory=list)
    remote_ops: list[CrdtDeltaOp] = Field(default_factory=list)
    vault_boot_ms: float = Field(default=120.0, ge=0.0)


class OfflineSyncResponse(BaseModel):
    run_id: str
    tenant_id: str
    merged_doc_states: dict[str, str]
    conflicts_resolved: int
    boot_sla_met: bool
    vault_boot_ms: float
    sync_sha256: str


class OfflineDesktopRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    vault_name: str
    local_model: str
    vault_boot_ms: float
    boot_sla_met: bool
    merged_doc_count: int
    conflicts_resolved: int
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class OfflineDesktopListResponse(BaseModel):
    items: list[OfflineDesktopRunResponse]
    total: int
    limit: int
    offset: int
