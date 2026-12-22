"""SurrealDB repository, Safe Harbor PII scrubber, topic filter, and theme cluster engine for R41-F55."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Any

from core.prod_kernel import SurrealStateRepository
from research.meeting_ticket_ingest.r10_meeting_series_r21_ticket_cluster_auto_ingest_schema import (
    FEATURE_ID,
    TABLE_NAME,
    IngestSourceItem,
    ThemeCluster,
    TopicFilter,
)

# Ordered to avoid partial overlaps (e.g., emails before tokens, SSN/card before phone).
_PII_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "ssn",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        "[REDACTED_SSN]",
    ),
    (
        "credit_card",
        re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
        "[REDACTED_CARD]",
    ),
    (
        "ipv4",
        re.compile(
            r"\b(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}"
            r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\b"
        ),
        "[REDACTED_IP]",
    ),
    (
        "phone",
        re.compile(
            r"(?<!\w)(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]\d{3}[-.\s]\d{4}\b"
        ),
        "[REDACTED_PHONE]",
    ),
)

_KEYWORD_RE = re.compile(r"[a-z0-9]{3,}")

_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "that",
        "this",
        "with",
        "from",
        "have",
        "has",
        "had",
        "was",
        "were",
        "are",
        "been",
        "being",
        "will",
        "would",
        "could",
        "should",
        "shall",
        "may",
        "might",
        "must",
        "can",
        "not",
        "but",
        "yet",
        "nor",
        "also",
        "into",
        "onto",
        "upon",
        "over",
        "under",
        "about",
        "after",
        "before",
        "between",
        "through",
        "during",
        "without",
        "within",
        "along",
        "across",
        "behind",
        "beyond",
        "our",
        "your",
        "their",
        "its",
        "his",
        "her",
        "them",
        "they",
        "she",
        "who",
        "whom",
        "whose",
        "which",
        "what",
        "when",
        "where",
        "why",
        "how",
        "all",
        "any",
        "both",
        "each",
        "few",
        "more",
        "most",
        "other",
        "some",
        "such",
        "than",
        "too",
        "very",
        "just",
        "only",
        "own",
        "same",
        "then",
        "there",
        "here",
        "out",
        "off",
        "now",
        "new",
        "one",
        "two",
        "per",
        "via",
        "redacted",
        "email",
        "phone",
        "ssn",
        "card",
    }
)


def scrub_text_pii(text: str) -> tuple[str, int, set[str]]:
    """Redact emails, SSNs, credit-card digit runs, IPv4 addresses, and phone numbers."""
    redacted = text
    total_count = 0
    categories: set[str] = set()
    for category, pattern, replacement in _PII_PATTERNS:
        redacted, count = pattern.subn(replacement, redacted)
        if count > 0:
            total_count += count
            categories.add(category)
    return redacted, total_count, categories


def scrub_item_pii(item: IngestSourceItem) -> tuple[IngestSourceItem, int, set[str]]:
    """Apply Safe Harbor PII/PHI redaction across title, body_text, and speaker_or_customer."""
    title_clean, title_count, title_cats = scrub_text_pii(item.title)
    body_clean, body_count, body_cats = scrub_text_pii(item.body_text)
    speaker_clean: str | None = item.speaker_or_customer
    speaker_count = 0
    speaker_cats: set[str] = set()
    if item.speaker_or_customer is not None:
        speaker_clean, speaker_count, speaker_cats = scrub_text_pii(
            item.speaker_or_customer
        )
    scrubbed = IngestSourceItem(
        item_id=item.item_id,
        source_kind=item.source_kind,
        title=title_clean,
        body_text=body_clean,
        tags=list(item.tags),
        speaker_or_customer=speaker_clean,
    )
    return (
        scrubbed,
        title_count + body_count + speaker_count,
        title_cats | body_cats | speaker_cats,
    )


def _normalize_tag(tag: str) -> str:
    return re.sub(r"\s+", " ", tag.strip().lower())


def _extract_top_keywords(text: str, *, max_keywords: int = 3) -> list[str]:
    tokens = [
        tok
        for tok in _KEYWORD_RE.findall(text.lower())
        if tok not in _STOPWORDS and not tok.isdigit()
    ]
    if not tokens:
        return []
    counts = Counter(tokens)
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    return [word for word, _ in ranked[:max_keywords]]


def filter_items_by_topic(
    items: Sequence[IngestSourceItem],
    topic_filter: TopicFilter,
) -> tuple[list[IngestSourceItem], int]:
    """Gate out items failing exclude_topics, min_word_count, or include_topics rules."""
    include_terms = [
        t.strip().lower() for t in topic_filter.include_topics if t.strip()
    ]
    exclude_terms = [
        t.strip().lower() for t in topic_filter.exclude_topics if t.strip()
    ]
    accepted: list[IngestSourceItem] = []
    filtered_out = 0

    for item in items:
        combined_text = f"{item.title} {item.body_text}"
        word_count = len(combined_text.split())
        if word_count < topic_filter.min_word_count:
            filtered_out += 1
            continue

        searchable = f"{combined_text} {' '.join(item.tags)}".lower()
        if any(term in searchable for term in exclude_terms):
            filtered_out += 1
            continue
        if include_terms and not any(term in searchable for term in include_terms):
            filtered_out += 1
            continue
        accepted.append(item)

    return accepted, filtered_out


def cluster_themes(items: Sequence[IngestSourceItem]) -> list[ThemeCluster]:
    """Group ingested items by normalized tags and top stopword-filtered keywords."""
    buckets: dict[str, list[str]] = defaultdict(list)
    excerpts: dict[str, str] = {}

    for item in items:
        item_themes: set[str] = set()
        for raw_tag in item.tags:
            normalized = _normalize_tag(raw_tag)
            if normalized:
                item_themes.add(normalized)
        for keyword in _extract_top_keywords(f"{item.title} {item.body_text}"):
            item_themes.add(keyword)

        excerpt = item.body_text.strip()[:160]
        for theme in item_themes:
            if item.item_id not in buckets[theme]:
                buckets[theme].append(item.item_id)
            if theme not in excerpts:
                excerpts[theme] = excerpt

    clusters = [
        ThemeCluster(
            theme=theme,
            item_count=len(item_ids),
            item_ids=item_ids,
            sample_excerpt=excerpts.get(theme, ""),
        )
        for theme, item_ids in buckets.items()
    ]
    clusters.sort(key=lambda c: (-c.item_count, c.theme))
    return clusters


def process_ingest_items(
    items: Sequence[IngestSourceItem],
    *,
    topic_filter: TopicFilter,
    pii_scrub_enabled: bool,
) -> dict[str, Any]:
    """Run PII scrub -> topic-filter noise gate -> theme clustering rollup."""
    total_redactions = 0
    categories_found: set[str] = set()
    prepared_items: list[IngestSourceItem] = []

    for item in items:
        if pii_scrub_enabled:
            scrubbed, redaction_count, item_cats = scrub_item_pii(item)
            prepared_items.append(scrubbed)
            total_redactions += redaction_count
            categories_found.update(item_cats)
        else:
            prepared_items.append(item)

    ingested_items, filtered_out_count = filter_items_by_topic(
        prepared_items, topic_filter
    )
    ingested_count = len(ingested_items)
    total_count = len(prepared_items)
    tagged_count = sum(
        1 for item in ingested_items if any(t.strip() for t in item.tags)
    )
    tagged_ingest_rate_pct = (
        round((tagged_count / total_count) * 100.0, 2) if total_count > 0 else 0.0
    )
    theme_clusters = cluster_themes(ingested_items)

    return {
        "ingested_items": ingested_items,
        "ingested_count": ingested_count,
        "filtered_out_count": filtered_out_count,
        "tagged_ingest_rate_pct": tagged_ingest_rate_pct,
        "pii_redactions_count": total_redactions,
        "pii_categories_found": sorted(categories_found),
        "theme_clusters": theme_clusters,
    }


class MeetingTicketIngestRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F55 meeting-series & ticket-cluster auto-ingest."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
