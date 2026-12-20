"""SurrealDB repository and real pairwise contradiction, consensus & bias analyzer for R41-F47."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.contradiction_matrix.automated_contradiction_consensus_bias_matrix_schema import (
    FEATURE_ID,
    TABLE_NAME,
    ClaimEvidence,
)

_TOKEN_RE = re.compile(r"[a-zA-Z0-9]+")
_NUMBER_RE = re.compile(r"(?<![a-zA-Z])\d+(?:\.\d+)?%?")
_NEGATION_WORDS = frozenset(
    {
        "no",
        "not",
        "never",
        "none",
        "fails",
        "failed",
        "decline",
        "declined",
        "decreases",
        "decreased",
        "lower",
        "reject",
        "rejected",
        "false",
        "without",
    }
)
_ANTONYM_PAIRS: tuple[tuple[str, str], ...] = (
    ("increase", "decrease"),
    ("increased", "decreased"),
    ("increases", "decreases"),
    ("higher", "lower"),
    ("improve", "worsen"),
    ("improved", "worsened"),
    ("effective", "ineffective"),
    ("safe", "unsafe"),
    ("approved", "rejected"),
    ("growth", "contraction"),
)
_STOPWORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "of",
        "in",
        "on",
        "for",
        "to",
        "and",
        "or",
        "is",
        "are",
        "was",
        "were",
        "with",
        "by",
        "that",
        "this",
        "from",
        "at",
        "as",
    }
)


def _content_tokens(text: str) -> set[str]:
    return {
        t.lower()
        for t in _TOKEN_RE.findall(text)
        if len(t) > 2 and t.lower() not in _STOPWORDS
    }


def _has_negation(text: str) -> bool:
    tokens = {t.lower() for t in _TOKEN_RE.findall(text)}
    return bool(tokens & _NEGATION_WORDS)


def _detect_pairwise_conflicts(claims: list[ClaimEvidence]) -> list[dict[str, Any]]:
    """Run deterministic lexical/negation/antonym/numeric pairwise conflict detection across sources."""
    conflicts: list[dict[str, Any]] = []
    for i in range(len(claims)):
        for j in range(i + 1, len(claims)):
            c1, c2 = claims[i], claims[j]
            if c1.source_id == c2.source_id:
                continue
            reasons: list[str] = []
            if (c1.stance == "supports" and c2.stance == "contradicts") or (
                c1.stance == "contradicts" and c2.stance == "supports"
            ):
                reasons.append("stance_opposition")

            t1 = _content_tokens(c1.summary)
            t2 = _content_tokens(c2.summary)
            union = t1 | t2
            jaccard = (len(t1 & t2) / len(union)) if union else 0.0

            if jaccard >= 0.15:
                if _has_negation(c1.summary) != _has_negation(c2.summary):
                    reasons.append("negation_polarity_mismatch")
                for pos_word, neg_word in _ANTONYM_PAIRS:
                    if (pos_word in t1 and neg_word in t2) or (
                        neg_word in t1 and pos_word in t2
                    ):
                        reasons.append(f"antonym_pair:{pos_word}/{neg_word}")
                        break
                nums1 = set(_NUMBER_RE.findall(c1.summary))
                nums2 = set(_NUMBER_RE.findall(c2.summary))
                if nums1 and nums2 and nums1 != nums2:
                    reasons.append("numeric_divergence")

            if reasons:
                conflicts.append(
                    {
                        "claim_a": c1.claim_id,
                        "source_a": c1.source_id,
                        "claim_b": c2.claim_id,
                        "source_b": c2.source_id,
                        "lexical_overlap": round(jaccard, 4),
                        "reasons": reasons,
                    }
                )
    return conflicts


def summarize_claim_matrix(
    *, tenant_id: str, topic: str, claims: list[ClaimEvidence]
) -> dict[str, Any]:
    distinct_sources = {c.source_id for c in claims}
    if len(distinct_sources) < 2:
        raise InvalidInputError(
            "Contradiction matrix requires claims from at least 2 distinct sources."
        )
    supporting = sum(1 for c in claims if c.stance == "supports")
    contradicting = sum(1 for c in claims if c.stance == "contradicts")
    neutral = sum(1 for c in claims if c.stance == "neutral")
    pairwise_conflicts = _detect_pairwise_conflicts(claims)

    # Herfindahl-Hirschman source-concentration index (0..1; higher = more single-source bias)
    source_counts = Counter(c.source_id for c in claims)
    total_claims = len(claims)
    source_bias_hhi = round(
        sum((cnt / total_claims) ** 2 for cnt in source_counts.values()), 4
    )

    conflict_detected = bool(
        (supporting > 0 and contradicting > 0) or len(pairwise_conflicts) > 0
    )
    digest = sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "topic": topic,
                "claims": [c.model_dump() for c in claims],
                "pairwise_conflicts": pairwise_conflicts,
                "source_bias_hhi": source_bias_hhi,
            }
        )
    )
    return {
        "supporting_count": supporting,
        "contradicting_count": contradicting,
        "neutral_count": neutral,
        "distinct_sources": len(distinct_sources),
        "conflict_detected": conflict_detected,
        "pairwise_conflicts": pairwise_conflicts,
        "source_bias_hhi": source_bias_hhi,
        "matrix_sha256": digest,
    }


class ContradictionMatrixRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F47 contradiction & consensus matrices."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
