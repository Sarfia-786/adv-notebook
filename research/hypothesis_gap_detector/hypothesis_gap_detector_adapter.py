"""SurrealDB repository and 2-hop cross-domain bridge-node hypothesis detector for R41-F76."""

from __future__ import annotations

import json
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.hypothesis_gap_detector.hypothesis_gap_detector_schema import (
    FEATURE_ID,
    TABLE_NAME,
    CitationEdgeItem,
)


def discover_cross_domain_bridges(
    *,
    run_id: str,
    tenant_id: str,
    edges: list[CitationEdgeItem],
    min_confidence: float = 0.75,
) -> dict[str, Any]:
    """Find novel 2-hop cross-domain hypotheses (A -> B -> C) with verified citations and no direct A->C edge."""
    direct_pairs: set[tuple[str, str]] = set()
    outgoing: dict[str, list[CitationEdgeItem]] = {}

    for edge in edges:
        if edge.confidence < min_confidence:
            continue
        direct_pairs.add((edge.source_concept, edge.target_concept))
        outgoing.setdefault(edge.source_concept, []).append(edge)

    seen_triples: set[tuple[str, str, str]] = set()
    bridges: list[dict[str, Any]] = []

    for e1 in edges:
        if e1.confidence < min_confidence:
            continue
        for e2 in outgoing.get(e1.target_concept, []):
            if e2.target_concept == e1.source_concept:
                continue
            if e1.domain == e2.domain:
                continue
            if (e1.source_concept, e2.target_concept) in direct_pairs:
                continue
            triple = (e1.source_concept, e1.target_concept, e2.target_concept)
            if triple in seen_triples:
                continue
            seen_triples.add(triple)
            bridges.append(
                {
                    "concept_a": e1.source_concept,
                    "bridge_concept": e1.target_concept,
                    "concept_c": e2.target_concept,
                    "domain_a": e1.domain,
                    "domain_c": e2.domain,
                    "citations": [e1.citation_id, e2.citation_id],
                    "combined_confidence": round(e1.confidence * e2.confidence, 4),
                }
            )

    bridges.sort(
        key=lambda b: (-b["combined_confidence"], b["concept_a"], b["concept_c"])
    )
    discovery_sha256 = sha256_hex(
        json.dumps(
            {"run_id": run_id, "tenant_id": tenant_id, "bridges": bridges},
            sort_keys=True,
        )
    )
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "bridge_hypotheses": bridges,
        "novel_link_count": len(bridges),
        "discovery_sha256": discovery_sha256,
    }


class HypothesisGapDetectorRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F76."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
