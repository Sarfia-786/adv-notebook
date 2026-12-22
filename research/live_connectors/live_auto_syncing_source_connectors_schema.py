"""Pydantic v2 schemas for R41-F54 (Live Auto-Syncing Source Connectors)."""

from __future__ import annotations

import hashlib
import re
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

FEATURE_ID = "R41-F54"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_live_connectors_f54"
CANONICAL_ROUTE = "/api/v2/adv_notebook/live-auto-syncing-source-connectors"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f54-live-connectors"
EVENT_TYPE = "com.strataiq.r41.live_auto_syncing_source_connectors.v1"
DELTA_SYNC_SLA_SECONDS = 300.0

_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")

ConnectorType = Literal["google_drive", "notion", "git", "arxiv", "rss_atom"]
ConnectorStatus = Literal["active", "paused", "syncing", "error", "disabled"]


class ConnectorItem(BaseModel):
    """Represents a single remote source item tracked for incremental SHA-256/ETag diffing."""

    model_config = ConfigDict(extra="forbid")

    external_id: str = Field(min_length=1, max_length=256)
    title: str = Field(min_length=1, max_length=512)
    content_sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)
    content_preview: Optional[str] = Field(default=None, max_length=10000)
    etag: Optional[str] = Field(default=None, max_length=256)
    updated_at: Optional[str] = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _ensure_sha256(self) -> ConnectorItem:
        if self.content_sha256 is not None:
            normalized = self.content_sha256.strip().lower()
            if not _SHA256_HEX_RE.match(normalized):
                raise ValueError(
                    "content_sha256 must be a valid 64-character hex string."
                )
            self.content_sha256 = normalized
        elif self.content_preview is not None:
            self.content_sha256 = hashlib.sha256(
                self.content_preview.encode("utf-8")
            ).hexdigest()
        else:
            material = f"{self.external_id.strip()}\0{self.title.strip()}"
            self.content_sha256 = hashlib.sha256(material.encode("utf-8")).hexdigest()
        return self


class KnownItemMeta(BaseModel):
    """Stored baseline metadata for a previously synced source item."""

    content_sha256: str
    etag: Optional[str] = None
    title: str


class SyncDiffResult(BaseModel):
    """Incremental diff summary produced by ETag conditional fetch & SHA-256 comparison."""

    added_ids: list[str] = Field(default_factory=list)
    modified_ids: list[str] = Field(default_factory=list)
    unchanged_ids: list[str] = Field(default_factory=list)
    deleted_ids: list[str] = Field(default_factory=list)
    added_count: int = 0
    modified_count: int = 0
    unchanged_count: int = 0
    deleted_count: int = 0
    etag_304_skipped: int = 0
    simulated_etag_304: bool = False
    sync_duration_sec: float = 0.0
    delta_sync_sla_met: bool = True


class ConnectorCreateRequest(BaseModel):
    """Request payload to register and initially sync a live source connector."""

    model_config = ConfigDict(extra="forbid")

    connector_name: str = Field(min_length=2, max_length=160)
    connector_type: ConnectorType
    source_url: str = Field(min_length=1, max_length=2048)
    sync_interval_minutes: int = Field(default=60, ge=1, le=1440)
    cron_expression: Optional[str] = Field(default=None, max_length=128)
    items: list[ConnectorItem] = Field(default_factory=list, max_length=1000)
    collection_etag: Optional[str] = Field(default=None, max_length=256)


class ConnectorUpdateRequest(BaseModel):
    """Request payload to update connector configuration with optimistic locking."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    connector_name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    source_url: Optional[str] = Field(default=None, min_length=1, max_length=2048)
    sync_interval_minutes: Optional[int] = Field(default=None, ge=1, le=1440)
    cron_expression: Optional[str] = Field(default=None, max_length=128)
    status_override: Optional[ConnectorStatus] = None


class ConnectorSyncRequest(BaseModel):
    """Request payload to trigger an incremental ETag/SHA-256 delta sync."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    items: list[ConnectorItem] = Field(default_factory=list, max_length=1000)
    simulated_etag_304: bool = False
    collection_etag: Optional[str] = Field(default=None, max_length=256)


class ConnectorRunResponse(BaseModel):
    """API response model representing a persisted live source connector."""

    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    connector_name: str
    connector_type: ConnectorType
    source_url: str
    sync_interval_minutes: int
    cron_expression: Optional[str] = None
    collection_etag: Optional[str] = None
    known_items: dict[str, KnownItemMeta]
    known_item_count: int
    added_count: int
    modified_count: int
    unchanged_count: int
    deleted_count: int
    etag_304_skipped: int
    last_diff: SyncDiffResult
    delta_sync_sla_met: bool
    sync_count: int
    manifest_sha256: str
    last_synced_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class ConnectorListResponse(BaseModel):
    """Paginated list response for live source connectors."""

    schema_version: str = CONTRACT_VERSION
    items: list[ConnectorRunResponse]
    total: int
    degraded: bool = False
