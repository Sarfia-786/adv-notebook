"""R38 Unified AI Router & DLP Guardrails (`R41-F10`) package."""

from __future__ import annotations

from ai.router.r38_unified_ai_router_dlp_guardrails_adapter import (
    AiRouterRepository,
    scan_and_apply_dlp,
    select_pareto_model,
)
from ai.router.r38_unified_ai_router_dlp_guardrails_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    ENTITY_TABLE,
    EVENT_TYPE,
    FEATURE_ID,
    AiRouterCreateRequest,
    AiRouterListResponse,
    AiRouterRunResponse,
    AiRouterUpdateRequest,
    CandidateModelInput,
)
from ai.router.r38_unified_ai_router_dlp_guardrails_service import (
    AiRouterService,
    get_ai_router_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "ENTITY_TABLE",
    "EVENT_TYPE",
    "FEATURE_ID",
    "AiRouterCreateRequest",
    "AiRouterListResponse",
    "AiRouterRepository",
    "AiRouterRunResponse",
    "AiRouterService",
    "AiRouterUpdateRequest",
    "CandidateModelInput",
    "get_ai_router_service",
    "scan_and_apply_dlp",
    "select_pareto_model",
]
