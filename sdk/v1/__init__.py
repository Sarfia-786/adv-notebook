"""R41-F16: Frozen v1.0 OpenAPI/gRPC & Typed Client SDKs."""

from sdk.v1.frozen_v1_0_openapi_grpc_typed_client_sdks_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
)
from sdk.v1.frozen_v1_0_openapi_grpc_typed_client_sdks_service import (
    SdkV1GrantService,
    get_sdk_v1_service,
    reset_sdk_v1_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "SdkV1GrantService",
    "TABLE_NAME",
    "get_sdk_v1_service",
    "reset_sdk_v1_service",
]
