"""Structured Literature Evidence Matrix (`R41-F07`) core package."""

from __future__ import annotations

from core.structured.structured_literature_evidence_matrix_adapter import (
    EvidenceMatrixRepository,
    build_evidence_matrix,
    validate_webhook_url,
)
from core.structured.structured_literature_evidence_matrix_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    ENTITY_TABLE,
    EVENT_TYPE,
    FEATURE_ID,
    EvidenceCellInput,
    EvidenceMatrixCreateRequest,
    EvidenceMatrixListResponse,
    EvidenceMatrixRunResponse,
    EvidenceMatrixUpdateRequest,
)
from core.structured.structured_literature_evidence_matrix_service import (
    EvidenceMatrixService,
    get_evidence_matrix_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "ENTITY_TABLE",
    "EVENT_TYPE",
    "EvidenceCellInput",
    "EvidenceMatrixCreateRequest",
    "EvidenceMatrixListResponse",
    "EvidenceMatrixRepository",
    "EvidenceMatrixRunResponse",
    "EvidenceMatrixService",
    "EvidenceMatrixUpdateRequest",
    "FEATURE_ID",
    "build_evidence_matrix",
    "get_evidence_matrix_service",
    "validate_webhook_url",
]
