"""SurrealDB repository and normalized bounding-box grounding helpers for R41-F45."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.bbox_citations.visual_bounding_box_pdf_slide_citation_grounding_schema import (
    FEATURE_ID,
    TABLE_NAME,
    BboxAnchor,
)

ACCURACY_SLA_THRESHOLD_PCT = 96.0


def validate_bbox_anchors(anchors: Sequence[BboxAnchor]) -> None:
    """Validate that every bounding-box anchor is within [0.0, 1.0] and has positive area."""
    for index, anchor in enumerate(anchors):
        if not (
            0.0 <= anchor.x0 < anchor.x1 <= 1.0 and 0.0 <= anchor.y0 < anchor.y1 <= 1.0
        ):
            raise InvalidInputError(
                f"Invalid bounding box at anchor index {index}: require 0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0."
            )


def compute_accuracy_sla_met(*, jump_accuracy_pct: float) -> bool:
    """Return whether jump accuracy meets the 96.0% grounding SLA threshold."""
    return jump_accuracy_pct >= ACCURACY_SLA_THRESHOLD_PCT


def compute_span_binding_digest(
    *,
    tenant_id: str,
    source_id: str,
    claim_text: str,
    anchors: Sequence[dict[str, Any]],
) -> str:
    """Compute a deterministic SHA-256 digest binding claim text to source anchors."""
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "source_id": source_id,
                "claim_text": claim_text,
                "anchors": list(anchors),
            }
        )
    )


class BboxCitationRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F45 visual bounding-box citation grounding."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
