"""Embedded analytics and executive dashboards package (R41-F23)."""

from analytics.bi.r37_embedded_analytics_executive_dashboards_adapter import (
    EmbeddedAnalyticsRepository,
    mint_embed_jwt,
    verify_embed_jwt,
)
from analytics.bi.r37_embedded_analytics_executive_dashboards_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
    BiScheduleCreateRequest,
    BiScheduleListResponse,
    BiScheduleRunResponse,
    BiScheduleUpdateRequest,
)
from analytics.bi.r37_embedded_analytics_executive_dashboards_service import (
    EmbeddedAnalyticsService,
    get_embedded_analytics_service,
    reset_embedded_analytics_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "TABLE_NAME",
    "BiScheduleCreateRequest",
    "BiScheduleListResponse",
    "BiScheduleRunResponse",
    "BiScheduleUpdateRequest",
    "EmbeddedAnalyticsRepository",
    "EmbeddedAnalyticsService",
    "get_embedded_analytics_service",
    "mint_embed_jwt",
    "reset_embedded_analytics_service",
    "verify_embed_jwt",
]
