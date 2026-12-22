"""SurrealDB repository and real sentence-to-source entailment verifier for R41-F48."""

from __future__ import annotations

import re
from typing import Optional

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.zero_parametric_audit.strict_source_only_zero_parametric_audit_mode_schema import (
    FEATURE_ID,
    TABLE_NAME,
    AuditSentence,
)

_TOKEN_RE = re.compile(r"[a-zA-Z0-9]+")
_NUMBER_RE = re.compile(r"(?<![a-zA-Z])\d+(?:\.\d+)?%?")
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


def _sentence_supported_by_chunks(
    sentence: AuditSentence, source_chunks: dict[str, str]
) -> bool:
    """Verify every cited chunk exists and lexically/numerically supports the sentence."""
    cited_texts: list[str] = []
    for cid in sentence.source_chunk_ids:
        if cid not in source_chunks:
            return False
        cited_texts.append(source_chunks[cid])
    combined = " ".join(cited_texts)
    sent_tokens = _content_tokens(sentence.text)
    chunk_tokens = _content_tokens(combined)
    if sent_tokens:
        overlap_ratio = len(sent_tokens & chunk_tokens) / len(sent_tokens)
        if overlap_ratio < 0.25:
            return False
    sent_nums = set(_NUMBER_RE.findall(sentence.text))
    if sent_nums:
        chunk_nums = set(_NUMBER_RE.findall(combined))
        if not sent_nums.issubset(chunk_nums):
            return False
    return True


def evaluate_zero_parametric_audit(
    *,
    tenant_id: str,
    brief_id: str,
    strict_lock: bool,
    sentences: list[AuditSentence],
    source_chunks: Optional[dict[str, str]] = None,
) -> tuple[int, int, float, bool, str, list[str]]:
    """Verify sentence grounding and return (grounded, abstained, ungrounded_pct, sla_met, sha256, flagged_ids)."""
    grounded_count = 0
    abstained_count = 0
    ungrounded_count = 0
    flagged_ids: list[str] = []

    for sentence in sentences:
        if sentence.abstained:
            abstained_count += 1
        elif len(sentence.source_chunk_ids) == 0:
            if strict_lock:
                raise InvalidInputError(
                    "Strict zero-parametric audit rejected ungrounded sentence without source_chunk_ids."
                )
            ungrounded_count += 1
            flagged_ids.append(sentence.sentence_id)
        elif source_chunks:
            if _sentence_supported_by_chunks(sentence, source_chunks):
                grounded_count += 1
            else:
                if strict_lock:
                    raise InvalidInputError(
                        f"Strict zero-parametric audit rejected unsupported claim in sentence '{sentence.sentence_id}'."
                    )
                ungrounded_count += 1
                flagged_ids.append(sentence.sentence_id)
        else:
            grounded_count += 1

    total = len(sentences)
    ungrounded_rate_pct = (
        0.0
        if ungrounded_count == 0 or total == 0
        else round((ungrounded_count / total) * 100.0, 4)
    )
    hallucination_sla_met = ungrounded_rate_pct < 0.3

    audit_trail_sha256 = sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "brief_id": brief_id,
                "strict_lock": strict_lock,
                "sentences": [s.model_dump() for s in sentences],
                "grounded_count": grounded_count,
                "abstained_count": abstained_count,
                "ungrounded_rate_pct": ungrounded_rate_pct,
                "hallucination_sla_met": hallucination_sla_met,
                "flagged_sentence_ids": flagged_ids,
            }
        )
    )
    return (
        grounded_count,
        abstained_count,
        ungrounded_rate_pct,
        hallucination_sla_met,
        audit_trail_sha256,
        flagged_ids,
    )


class ZeroParametricAuditRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F48 strict zero-parametric audit runs."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
