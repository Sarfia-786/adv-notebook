"""Automated Contract, Load & Regression CI Suite (`R41-F15`) core package."""

from __future__ import annotations

from core.ci_suite.automated_contract_load_regression_ci_suite_adapter import (
    CiQualityRepository,
    evaluate_ci_quality_gate,
)
from core.ci_suite.automated_contract_load_regression_ci_suite_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    ENTITY_TABLE,
    EVENT_TYPE,
    FEATURE_ID,
    CiQualityCreateRequest,
    CiQualityListResponse,
    CiQualityRunResponse,
    CiQualityUpdateRequest,
    ContractCheckInput,
)
from core.ci_suite.automated_contract_load_regression_ci_suite_service import (
    CiQualityService,
    get_ci_quality_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "CiQualityCreateRequest",
    "CiQualityListResponse",
    "CiQualityRepository",
    "CiQualityRunResponse",
    "CiQualityService",
    "CiQualityUpdateRequest",
    "ContractCheckInput",
    "ENTITY_TABLE",
    "EVENT_TYPE",
    "FEATURE_ID",
    "evaluate_ci_quality_gate",
    "get_ci_quality_service",
]
