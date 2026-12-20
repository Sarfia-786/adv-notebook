"""R41-F36: Active-Active Multi-Region Geo-Replication."""

from infra.multi_region.active_active_multi_region_geo_replication_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
)
from infra.multi_region.active_active_multi_region_geo_replication_service import (
    MultiRegionGeoService,
    get_multi_region_service,
    reset_multi_region_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "MultiRegionGeoService",
    "TABLE_NAME",
    "get_multi_region_service",
    "reset_multi_region_service",
]
