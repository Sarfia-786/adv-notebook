"""R41-F21: Edge Caching, Streaming & Latency Optimization."""

from core.perf.edge_caching_streaming_latency_optimization_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
)
from core.perf.edge_caching_streaming_latency_optimization_service import (
    PerfCacheService,
    get_perf_cache_service,
    reset_perf_cache_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "PerfCacheService",
    "TABLE_NAME",
    "get_perf_cache_service",
    "reset_perf_cache_service",
]
