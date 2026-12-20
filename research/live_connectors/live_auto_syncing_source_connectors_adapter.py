"""SurrealDB repository, SSRF/cron validation, and ETag/SHA-256 diff engine for R41-F54."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any, Optional

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError
from open_notebook.utils.url_validation import validate_url
from research.live_connectors.live_auto_syncing_source_connectors_schema import (
    DELTA_SYNC_SLA_SECONDS,
    FEATURE_ID,
    TABLE_NAME,
    ConnectorItem,
    SyncDiffResult,
)

# Strict 5-field standard cron expression: minute hour dom month dow
_CRON_FIELD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "minute",
        re.compile(
            r"^(\*|[0-5]?\d)(/[1-9]\d?)?$|^([0-5]?\d-[0-5]?\d)(/[1-9]\d?)?$|^([0-5]?\d)(,[0-5]?\d)+$"
        ),
    ),
    (
        "hour",
        re.compile(
            r"^(\*|([01]?\d|2[0-3]))(/[1-9]\d?)?$|^(([01]?\d|2[0-3])-([01]?\d|2[0-3]))(/[1-9]\d?)?$|^([01]?\d|2[0-3])(,([01]?\d|2[0-3]))+$"
        ),
    ),
    (
        "day_of_month",
        re.compile(
            r"^(\*|([1-9]|[12]\d|3[01]))(/[1-9]\d?)?$|^(([1-9]|[12]\d|3[01])-([1-9]|[12]\d|3[01]))(/[1-9]\d?)?$|^([1-9]|[12]\d|3[01])(,([1-9]|[12]\d|3[01]))+$"
        ),
    ),
    (
        "month",
        re.compile(
            r"^(\*|([1-9]|1[0-2]))(/[1-9]\d?)?$|^(([1-9]|1[0-2])-([1-9]|1[0-2]))(/[1-9]\d?)?$|^([1-9]|1[0-2])(,([1-9]|1[0-2]))+$"
        ),
    ),
    (
        "day_of_week",
        re.compile(
            r"^(\*|[0-7])(/[1-9]\d?)?$|^([0-7]-[0-7])(/[1-9]\d?)?$|^([0-7])(,[0-7])+$"
        ),
    ),
)


def validate_cron_expression(cron_expression: Optional[str]) -> Optional[str]:
    """Validate an optional strict 5-field cron expression."""
    if cron_expression is None:
        return None
    cleaned = cron_expression.strip()
    if not cleaned:
        raise InvalidInputError("cron_expression cannot be blank when provided.")
    fields = cleaned.split()
    if len(fields) != 5:
        raise InvalidInputError(
            "cron_expression must have exactly 5 whitespace-separated fields "
            "(minute hour day-of-month month day-of-week)."
        )
    for field_val, (field_name, pattern) in zip(fields, _CRON_FIELD_PATTERNS):
        if not pattern.match(field_val):
            raise InvalidInputError(
                f"Invalid cron_expression {field_name} field: '{field_val}'."
            )
    return " ".join(fields)


async def validate_connector_source_url(source_url: str, connector_type: str) -> str:
    """Enforce SSRF protection on connector source_url via shared url_validation."""
    cleaned = source_url.strip()
    if not cleaned:
        raise InvalidInputError("source_url must be a non-empty http/https URL.")
    try:
        await validate_url(cleaned, connector_type)
    except ValueError as exc:
        raise InvalidInputError(f"Blocked or invalid source_url: {exc}") from exc
    return cleaned


def build_known_items_map(
    items: Sequence[ConnectorItem],
) -> dict[str, dict[str, Any]]:
    """Convert validated ConnectorItem list to deterministic known_items mapping."""
    known: dict[str, dict[str, Any]] = {}
    for item in items:
        ext_id = item.external_id.strip()
        if not ext_id:
            raise InvalidInputError("ConnectorItem external_id must be non-empty.")
        if ext_id in known:
            raise InvalidInputError(
                f"Duplicate external_id '{ext_id}' in connector item batch."
            )
        digest = item.content_sha256
        if digest is None:
            raise InvalidInputError(
                f"Missing content_sha256 digest for item '{ext_id}'."
            )
        known[ext_id] = {
            "content_sha256": digest,
            "etag": item.etag.strip() if item.etag and item.etag.strip() else None,
            "title": item.title.strip(),
        }
    return known


def compute_manifest_sha256(known_items: dict[str, dict[str, Any]]) -> str:
    """Compute a deterministic SHA-256 manifest digest over the known_items snapshot."""
    return sha256_hex(canonical_json(known_items))


def compute_incremental_diff(
    previous_known_items: dict[str, dict[str, Any]],
    incoming_items: Sequence[ConnectorItem],
    *,
    simulated_etag_304: bool = False,
    previous_collection_etag: Optional[str] = None,
    incoming_collection_etag: Optional[str] = None,
    sync_duration_sec: float = 0.0,
) -> tuple[dict[str, dict[str, Any]], SyncDiffResult]:
    """Compute an exact incremental diff using ETag conditional checks and SHA-256 digests."""
    duration = round(max(0.0, sync_duration_sec), 6)
    sla_met = duration < DELTA_SYNC_SLA_SECONDS

    collection_etag_match = (
        incoming_collection_etag is not None
        and previous_collection_etag is not None
        and incoming_collection_etag.strip() != ""
        and incoming_collection_etag.strip() == previous_collection_etag.strip()
    )

    if simulated_etag_304 or collection_etag_match:
        unchanged_ids = sorted(previous_known_items.keys())
        skipped_count = len(unchanged_ids)
        return (
            dict(previous_known_items),
            SyncDiffResult(
                added_ids=[],
                modified_ids=[],
                unchanged_ids=unchanged_ids,
                deleted_ids=[],
                added_count=0,
                modified_count=0,
                unchanged_count=len(unchanged_ids),
                deleted_count=0,
                etag_304_skipped=skipped_count,
                simulated_etag_304=simulated_etag_304,
                sync_duration_sec=duration,
                delta_sync_sla_met=sla_met,
            ),
        )

    incoming_map = build_known_items_map(incoming_items)
    added_ids: list[str] = []
    modified_ids: list[str] = []
    unchanged_ids = []
    etag_304_skipped = 0

    for ext_id, meta in incoming_map.items():
        if ext_id not in previous_known_items:
            added_ids.append(ext_id)
            continue
        prev = previous_known_items[ext_id]
        prev_etag = prev.get("etag")
        cur_etag = meta.get("etag")
        if (
            isinstance(prev_etag, str)
            and prev_etag
            and isinstance(cur_etag, str)
            and cur_etag
            and cur_etag == prev_etag
        ):
            etag_304_skipped += 1
            unchanged_ids.append(ext_id)
        elif meta["content_sha256"] == prev.get("content_sha256"):
            unchanged_ids.append(ext_id)
        else:
            modified_ids.append(ext_id)

    deleted_ids = sorted(set(previous_known_items.keys()) - set(incoming_map.keys()))
    added_ids.sort()
    modified_ids.sort()
    unchanged_ids.sort()

    diff = SyncDiffResult(
        added_ids=added_ids,
        modified_ids=modified_ids,
        unchanged_ids=unchanged_ids,
        deleted_ids=deleted_ids,
        added_count=len(added_ids),
        modified_count=len(modified_ids),
        unchanged_count=len(unchanged_ids),
        deleted_count=len(deleted_ids),
        etag_304_skipped=etag_304_skipped,
        simulated_etag_304=False,
        sync_duration_sec=duration,
        delta_sync_sla_met=sla_met,
    )
    return incoming_map, diff


class LiveConnectorsRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F54 live auto-syncing source connectors."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
