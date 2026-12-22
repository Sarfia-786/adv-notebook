"""Pydantic v2 contract schemas for R41-F17 (Postgres/Object-Store Partitioning & Backup)."""

from __future__ import annotations

import re
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

FEATURE_ID = "R41-F17"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_storage_partition_catalog_f17"
CANONICAL_ROUTE = "/api/v2/adv_notebook/postgres-object-store-partitioning-backup"
ALIAS_ROUTE = "/api/v2/adv_notebook/storage-partitions"
EVENT_TYPE = "com.strataiq.r41.postgres_object_store_partitioning_backup.v1"

BackupMode = Literal["full", "incremental", "wal_archive"]
CatalogStatus = Literal["scheduled", "verified", "archived"]

_BUCKET_RE = re.compile(r"^\d{4}-(?:0[1-9]|1[0-2])(?:-(?:0[1-9]|[12]\d|3[01]))?$")


class StoragePartitionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    catalog_name: str = Field(min_length=1, max_length=120)
    shard_count: int = Field(default=16, ge=2, le=1024)
    time_bucket: str = Field(default="2026-12", min_length=7, max_length=10)
    retention_days: int = Field(default=365, ge=7, le=3650)
    object_store_uri: str = Field(min_length=8, max_length=512)
    backup_mode: BackupMode = "incremental"
    estimated_rows: int = Field(default=100000, ge=1, le=5000000000)

    @field_validator("time_bucket")
    @classmethod
    def validate_time_bucket(cls, value: str) -> str:
        clean = value.strip()
        if not _BUCKET_RE.match(clean):
            raise ValueError("time_bucket must be YYYY-MM or YYYY-MM-DD.")
        return clean


class StoragePartitionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    retention_days: Optional[int] = Field(default=None, ge=7, le=3650)
    backup_mode: Optional[BackupMode] = None
    status_override: Optional[CatalogStatus] = None


class StoragePartitionRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    catalog_name: str
    shard_count: int
    assigned_shard: int
    partition_key: str
    time_bucket: str
    retention_days: int
    object_store_uri: str
    backup_mode: str
    estimated_rows: int
    backup_manifest_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class StoragePartitionListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[StoragePartitionRunResponse]
    total: int
    degraded: bool = False
