"""Pydantic v2 contract schemas for R41-F21 (Edge Caching, Streaming & Latency Optimization)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F21"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_perf_benchmark_runs_f21"
CANONICAL_ROUTE = "/api/v2/adv_notebook/edge-caching-streaming-latency-optimization"
ALIAS_ROUTE = "/api/v2/adv_notebook/perf-cache"
EVENT_TYPE = "com.strataiq.r41.edge_caching_streaming_latency_optimization.v1"

CacheStrategy = Literal["singleflight_lru", "adaptive_redis", "edge_swr"]
PerfRunStatus = Literal["optimized", "below_target", "paused"]


class PerfBenchmarkCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    benchmark_name: str = Field(min_length=1, max_length=120)
    cache_strategy: CacheStrategy = "singleflight_lru"
    ttl_seconds: int = Field(default=120, ge=5, le=86400)
    baseline_p95_ms: float = Field(gt=0.0, le=60000.0)
    observed_p95_ms: float = Field(gt=0.0, le=60000.0)
    coalesced_requests: int = Field(default=0, ge=0, le=10000000)
    total_requests: int = Field(default=1, ge=1, le=10000000)


class PerfBenchmarkUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    ttl_seconds: Optional[int] = Field(default=None, ge=5, le=86400)
    observed_p95_ms: Optional[float] = Field(default=None, gt=0.0, le=60000.0)
    coalesced_requests: Optional[int] = Field(default=None, ge=0, le=10000000)
    status_override: Optional[PerfRunStatus] = None


class PerfBenchmarkRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    benchmark_name: str
    cache_strategy: str
    ttl_seconds: int
    baseline_p95_ms: float
    observed_p95_ms: float
    p95_reduction_pct: float
    sla_target_met: bool
    coalescing_ratio: float
    cache_key_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class PerfBenchmarkListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[PerfBenchmarkRunResponse]
    total: int
    degraded: bool = False


class EdgeCacheBenchmarkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_keys: list[str] = Field(min_length=1)
    cache_capacity: int = Field(default=16, ge=1, le=10000)
    concurrent_burst_keys: list[str] = Field(default_factory=list)
    origin_latency_ms: float = Field(default=120.0, gt=0)
    edge_latency_ms: float = Field(default=8.0, gt=0)


class EdgeCacheBenchmarkResponse(BaseModel):
    run_id: str
    tenant_id: str
    total_requests: int
    cache_hits: int
    cache_misses: int
    evictions: int
    hit_ratio: float
    singleflight_coalesced: int
    estimated_p50_ms: float
    estimated_p95_ms: float
    benchmark_sha256: str
