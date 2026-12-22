"""R41-F45: Visual Bounding-Box PDF & Slide Citation Grounding."""

from research.bbox_citations.visual_bounding_box_pdf_slide_citation_grounding_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
)
from research.bbox_citations.visual_bounding_box_pdf_slide_citation_grounding_service import (
    BboxCitationService,
    get_bbox_citation_service,
    reset_bbox_citation_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "BboxCitationService",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "TABLE_NAME",
    "get_bbox_citation_service",
    "reset_bbox_citation_service",
]
