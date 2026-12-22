"""SurrealDB repository and sign-off evaluation engine for R41-F66."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.peer_review_queue.peer_review_queue_schema import (
    FEATURE_ID,
    TABLE_NAME,
    ClaimSignOffItem,
)

_HIGH_RISK_LEVELS = frozenset({"high", "critical", "flagged"})


def evaluate_peer_review_signoff(
    *,
    run_id: str,
    tenant_id: str,
    reviewer_id: str,
    claims: list[ClaimSignOffItem],
) -> dict[str, Any]:
    """Evaluate claim-level peer-review sign-offs and compute a deterministic receipt."""
    total_claims = len(claims)
    verified_claims = 0
    unverified_high_risk_ids: list[str] = []
    section_statuses: dict[str, list[bool]] = defaultdict(list)

    claim_snapshot: list[dict[str, Any]] = []
    for claim in claims:
        if claim.verified:
            verified_claims += 1
        elif claim.risk_level.strip().lower() in _HIGH_RISK_LEVELS:
            unverified_high_risk_ids.append(claim.claim_id)
        section_statuses[claim.section].append(claim.verified)
        claim_snapshot.append(
            {
                "claim_id": claim.claim_id,
                "section": claim.section,
                "risk_level": claim.risk_level.strip().lower(),
                "verified": claim.verified,
                "reviewer_id": claim.reviewer_id or reviewer_id,
            }
        )

    parallel_sections_cleared = sorted(
        section for section, flags in section_statuses.items() if flags and all(flags)
    )
    ready_to_publish = len(unverified_high_risk_ids) == 0

    receipt_payload = json.dumps(
        {
            "run_id": run_id,
            "tenant_id": tenant_id,
            "reviewer_id": reviewer_id,
            "total_claims": total_claims,
            "verified_claims": verified_claims,
            "unverified_high_risk_ids": unverified_high_risk_ids,
            "parallel_sections_cleared": parallel_sections_cleared,
            "ready_to_publish": ready_to_publish,
            "claims": claim_snapshot,
        },
        sort_keys=True,
    )
    reviewer_receipt_sha256 = sha256_hex(receipt_payload)

    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "reviewer_id": reviewer_id,
        "total_claims": total_claims,
        "verified_claims": verified_claims,
        "unverified_high_risk_ids": unverified_high_risk_ids,
        "parallel_sections_cleared": parallel_sections_cleared,
        "ready_to_publish": ready_to_publish,
        "reviewer_receipt_sha256": reviewer_receipt_sha256,
    }


class PeerReviewQueueRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F66."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
