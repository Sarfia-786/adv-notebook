"""Pydantic v2 contract schemas for R41-F34 (Offline-First Responsive PWA & Push Alerts)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F34"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_mobile_sync_cursors_f34"
CANONICAL_ROUTE = "/api/v2/adv_notebook/offline-first-responsive-pwa-push-alerts"
ALIAS_ROUTE = "/api/v2/adv_notebook/pwa-sync"
EVENT_TYPE = "com.strataiq.r41.offline_first_responsive_pwa_push_alerts.v1"

StorageEngine = Literal["indexeddb", "opfs"]
MutationOp = Literal["upsert", "delete"]
PwaSyncStatus = Literal["synced", "reconciling", "revoked"]


class OfflineMutationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mutation_id: str = Field(min_length=1, max_length=64)
    entity_id: str = Field(min_length=1, max_length=120)
    op: MutationOp
    client_seq: int = Field(ge=1)


class PwaSyncCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=2, max_length=120)
    storage_engine: StorageEngine = "opfs"
    last_cursor: int = Field(default=0, ge=0)
    queued_mutations: list[OfflineMutationItem] = Field(min_length=1, max_length=200)
    push_endpoint_url: Optional[str] = Field(default=None, max_length=512)
    lighthouse_score: int = Field(default=98, ge=0, le=100)


class PwaSyncUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    additional_mutations: list[OfflineMutationItem] = Field(default_factory=list)
    status_override: Optional[PwaSyncStatus] = None


class PwaSyncRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    device_id: str
    storage_engine: str
    last_cursor: int
    next_cursor: int
    queued_mutations_count: int
    conflicts_resolved: int = 0
    merged_state: list[dict[str, Any]] = Field(default_factory=list)
    push_endpoint_url: Optional[str] = None
    lighthouse_score: int
    pwa_sla_met: bool
    cursor_digest_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class PwaSyncListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[PwaSyncRunResponse]
    total: int
    degraded: bool = False
