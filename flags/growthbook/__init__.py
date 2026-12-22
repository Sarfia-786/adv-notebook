"""R16 Feature Flags & Controlled Rollout SDK (`R41-F25`) package."""

from flags.growthbook.r16_feature_flags_controlled_rollout_sdk_adapter import (
    FeatureFlagsRepository,
    StickyBucketDecision,
    evaluate_sticky_bucket,
)
from flags.growthbook.r16_feature_flags_controlled_rollout_sdk_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
    FeatureFlagCreateRequest,
    FeatureFlagListResponse,
    FeatureFlagRunResponse,
    FeatureFlagUpdateRequest,
)
from flags.growthbook.r16_feature_flags_controlled_rollout_sdk_service import (
    FeatureFlagsService,
    get_feature_flags_service,
    reset_feature_flags_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "TABLE_NAME",
    "FeatureFlagCreateRequest",
    "FeatureFlagListResponse",
    "FeatureFlagRunResponse",
    "FeatureFlagUpdateRequest",
    "FeatureFlagsRepository",
    "FeatureFlagsService",
    "StickyBucketDecision",
    "evaluate_sticky_bucket",
    "get_feature_flags_service",
    "reset_feature_flags_service",
]
