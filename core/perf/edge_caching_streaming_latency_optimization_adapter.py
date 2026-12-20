"""SurrealDB repository and singleflight/latency helpers for R41-F21."""

from __future__ import annotations

import math
from collections import OrderedDict
from typing import Any, Optional

from core.perf.edge_caching_streaming_latency_optimization_schema import (
    FEATURE_ID,
    TABLE_NAME,
)
from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex


def compute_perf_metrics(
    *,
    baseline_p95_ms: float,
    observed_p95_ms: float,
    coalesced_requests: int,
    total_requests: int,
) -> tuple[float, bool, float]:
    """Compute P95 latency reduction %, 40% SLA flag, and singleflight coalescing ratio."""
    reduction_pct = round(
        ((baseline_p95_ms - observed_p95_ms) / max(0.001, baseline_p95_ms)) * 100.0, 2
    )
    sla_met = reduction_pct >= 40.0
    coalescing_ratio = round(
        min(1.0, float(coalesced_requests) / float(max(1, total_requests))), 4
    )
    return reduction_pct, sla_met, coalescing_ratio


def compute_cache_key_digest(
    *, tenant_id: str, benchmark_name: str, cache_strategy: str, ttl_seconds: int
) -> str:
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "benchmark_name": benchmark_name,
                "cache_strategy": cache_strategy,
                "ttl_seconds": ttl_seconds,
            }
        )
    )


def _empirical_percentile(sorted_values: list[float], percentile: float) -> float:
    """Compute nearest-rank empirical percentile over pre-sorted latencies."""
    if not sorted_values:
        return 0.0
    rank = math.ceil((percentile / 100.0) * len(sorted_values))
    idx = max(0, min(len(sorted_values) - 1, rank - 1))
    return round(sorted_values[idx], 3)


def simulate_edge_lru_and_singleflight(
    *,
    request_keys: list[str],
    cache_capacity: int = 16,
    concurrent_burst_keys: Optional[list[str]] = None,
    origin_latency_ms: float = 120.0,
    edge_latency_ms: float = 8.0,
) -> dict[str, Any]:
    """Simulate an exact OrderedDict LRU edge cache with singleflight burst coalescing."""
    cache: OrderedDict[str, bool] = OrderedDict()
    cache_hits = 0
    cache_misses = 0
    evictions = 0
    latencies: list[float] = []

    for key in request_keys:
        if key in cache:
            cache.move_to_end(key)
            cache_hits += 1
            latencies.append(float(edge_latency_ms))
        else:
            cache_misses += 1
            latencies.append(float(origin_latency_ms))
            if len(cache) >= cache_capacity:
                cache.popitem(last=False)
                evictions += 1
            cache[key] = True

    burst_keys = concurrent_burst_keys or []
    unique_burst_keys = len(set(burst_keys))
    singleflight_coalesced = max(0, len(burst_keys) - unique_burst_keys)

    total_requests = len(request_keys)
    hit_ratio = round(float(cache_hits) / float(max(1, total_requests)), 4)

    sorted_latencies = sorted(latencies)
    estimated_p50_ms = _empirical_percentile(sorted_latencies, 50.0)
    estimated_p95_ms = _empirical_percentile(sorted_latencies, 95.0)

    benchmark_sha256 = sha256_hex(
        canonical_json(
            {
                "request_keys": request_keys,
                "cache_capacity": cache_capacity,
                "concurrent_burst_keys": burst_keys,
                "origin_latency_ms": float(origin_latency_ms),
                "edge_latency_ms": float(edge_latency_ms),
                "total_requests": total_requests,
                "cache_hits": cache_hits,
                "cache_misses": cache_misses,
                "evictions": evictions,
                "hit_ratio": hit_ratio,
                "singleflight_coalesced": singleflight_coalesced,
                "estimated_p50_ms": estimated_p50_ms,
                "estimated_p95_ms": estimated_p95_ms,
            }
        )
    )

    return {
        "total_requests": total_requests,
        "cache_hits": cache_hits,
        "cache_misses": cache_misses,
        "evictions": evictions,
        "hit_ratio": hit_ratio,
        "singleflight_coalesced": singleflight_coalesced,
        "estimated_p50_ms": estimated_p50_ms,
        "estimated_p95_ms": estimated_p95_ms,
        "benchmark_sha256": benchmark_sha256,
    }


class PerfCacheRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F21 edge caching & perf benchmark runs."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
