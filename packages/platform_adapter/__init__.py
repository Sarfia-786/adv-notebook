"""R41-F40: Final Platform Integration — P6: StrataIQ Intelligence Cloud."""

from packages.platform_adapter.final_platform_integration_adapter import (
    ALLOWED_PARTICIPATING_REPOS,
    PlatformP6BindingRepository,
    compute_binding_attestation_sha256,
    compute_platform_slas,
    validate_participating_repos,
)
from packages.platform_adapter.final_platform_integration_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
    PlatformBindingCreateRequest,
    PlatformBindingListResponse,
    PlatformBindingRunResponse,
    PlatformBindingStatus,
    PlatformBindingUpdateRequest,
    PlatformId,
)
from packages.platform_adapter.final_platform_integration_service import (
    PlatformP6IntegrationService,
    get_platform_p6_service,
    reset_platform_p6_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "ALLOWED_PARTICIPATING_REPOS",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "PlatformBindingCreateRequest",
    "PlatformBindingListResponse",
    "PlatformBindingRunResponse",
    "PlatformBindingStatus",
    "PlatformBindingUpdateRequest",
    "PlatformId",
    "PlatformP6BindingRepository",
    "PlatformP6IntegrationService",
    "TABLE_NAME",
    "compute_binding_attestation_sha256",
    "compute_platform_slas",
    "get_platform_p6_service",
    "reset_platform_p6_service",
    "validate_participating_repos",
]
