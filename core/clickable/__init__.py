"""R41-F04: Clickable R01 PDF Bounding Citations core package."""

from __future__ import annotations

from core.clickable.clickable_r01_pdf_bounding_citations_adapter import (
    PdfCitationRepository,
    calibrate_and_ground_spans,
    validate_callback_url,
)
from core.clickable.clickable_r01_pdf_bounding_citations_schema import (
    CANONICAL_ROUTE,
    ENTITY_TABLE,
    EVENT_TYPE,
    FEATURE_ID,
    GroundedCitationSpan,
    PdfCitationCreateRequest,
    PdfCitationListResponse,
    PdfCitationRunResponse,
    PdfCitationUpdateRequest,
    PdfSpanInput,
)
from core.clickable.clickable_r01_pdf_bounding_citations_service import (
    PdfCitationService,
    get_pdf_citation_service,
)

__all__ = [
    "CANONICAL_ROUTE",
    "ENTITY_TABLE",
    "EVENT_TYPE",
    "FEATURE_ID",
    "GroundedCitationSpan",
    "PdfCitationCreateRequest",
    "PdfCitationListResponse",
    "PdfCitationRepository",
    "PdfCitationRunResponse",
    "PdfCitationService",
    "PdfCitationUpdateRequest",
    "PdfSpanInput",
    "calibrate_and_ground_spans",
    "get_pdf_citation_service",
    "validate_callback_url",
]
