"""Pydantic v2 contract schemas for R41-F36 (Active-Active Multi-Region Geo-Replication)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F36"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_regional_shard_directory_f36"
CANONICAL_ROUTE = "/api/v2/adv_notebook/active-active-multi-region-geo-replication"
ALIAS_ROUTE = "/api/v2/adv_notebook/multi-region"
EVENT_TYPE = "com.strataiq.r41.active_active_multi_region_geo_replication.v1"

ConsistencyMode = Literal["crdt_active_active", "quorum_strong", "async_geo"]
ShardStatus = Literal["replicated", "draining", "failover"]


class MultiRegionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    home_region: str = Field(min_length=2, max_length=32)
    replica_regions: list[str] = Field(min_length=1, max_length=8)
    consistency_mode: ConsistencyMode = "crdt_active_active"
    edge_ttfb_ms: float = Field(default=42.0, gt=0.0, le=5000.0)


class MultiRegionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    replica_regions: Optional[list[str]] = Field(
        default=None, min_length=1, max_length=8
    )
    edge_ttfb_ms: Optional[float] = Field(default=None, gt=0.0, le=5000.0)
    status_override: Optional[ShardStatus] = None


class MultiRegionRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    home_region: str
    replica_regions: list[str]
    consistency_mode: str
    edge_ttfb_ms: float
    ttfb_sla_met: bool
    quorum_size: int
    routing_table_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class MultiRegionListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[MultiRegionRunResponse]
    total: int
    degraded: bool = False


class RegionReplicaUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    region: str
    vector_clock: dict[str, int]
    payload_sha256: str
    healthy: bool = True
    replication_lag_ms: float = Field(default=0.0, ge=0.0)


class GeoReplicateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    replicas: list[RegionReplicaUpdate] = Field(min_length=1)
    quorum_size: int = Field(default=2, ge=1)


class GeoReplicateResponse(BaseModel):
    run_id: str
    tenant_id: str
    quorum_met: bool
    healthy_regions: list[str]
    merged_vector_clock: dict[str, int]
    concurrent_conflict_detected: bool
    winning_region: Optional[str]
    max_lag_ms: float
    replication_sha256: str
