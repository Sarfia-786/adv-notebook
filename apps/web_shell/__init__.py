"""Standalone Web Application shell package for R41-F38."""

from apps.web_shell.standalone_web_application_adapter import (
    StandaloneWebAppRepository,
    compute_cwv_sla_met,
    compute_session_digest,
)
from apps.web_shell.standalone_web_application_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
    ThemeToken,
    WebRoute,
    WebSessionCreateRequest,
    WebSessionListResponse,
    WebSessionRunResponse,
    WebSessionStatus,
    WebSessionUpdateRequest,
)
from apps.web_shell.standalone_web_application_service import (
    StandaloneWebAppService,
    get_standalone_web_service,
    reset_standalone_web_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "TABLE_NAME",
    "StandaloneWebAppRepository",
    "StandaloneWebAppService",
    "ThemeToken",
    "WebRoute",
    "WebSessionCreateRequest",
    "WebSessionListResponse",
    "WebSessionRunResponse",
    "WebSessionStatus",
    "WebSessionUpdateRequest",
    "compute_cwv_sla_met",
    "compute_session_digest",
    "get_standalone_web_service",
    "reset_standalone_web_service",
]
