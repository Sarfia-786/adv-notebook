"""SurrealDB repository, SSRF guard, and deterministic evidence matrix builder for R41-F07."""

from __future__ import annotations

import ipaddress
from typing import Any, Optional
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from core.structured.structured_literature_evidence_matrix_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    EvidenceCellInput,
)
from open_notebook.exceptions import InvalidInputError

_BLOCKED_HOSTS = frozenset(
    {"localhost", "127.0.0.1", "::1", "0.0.0.0", "metadata.google.internal"}
)


def validate_webhook_url(url: Optional[str]) -> Optional[str]:
    """Validate optional webhook URL against SSRF targets."""
    if url is None or not url.strip():
        return None
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise InvalidInputError(
            "Webhook URL must use http or https with a valid hostname."
        )
    host = parsed.hostname.lower().strip(".")
    if host in _BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        raise InvalidInputError(f"Webhook URL host '{host}' is blocked by SSRF policy.")
    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise InvalidInputError(
                f"Webhook URL IP '{host}' is blocked by SSRF policy."
            )
    except ValueError:
        pass
    return cleaned


def build_evidence_matrix(
    columns: list[str],
    cells: list[EvidenceCellInput],
) -> tuple[int, int, str, list[dict[str, Any]]]:
    """Validate, deduplicate, and hash evidence matrix cells deterministically.

    Every cell's `column_key` must be declared in `columns`. Duplicate
    `(source_id, column_key)` pairs are resolved deterministically by highest
    `confidence`, breaking ties by the lexicographically greater SHA-256 digest
    of the canonical cell JSON.

    Returns `(row_count, cell_count, matrix_digest, normalized_cells)`.
    """
    if not columns:
        raise InvalidInputError("Evidence matrix requires at least one column.")
    column_set = set(columns)

    best_by_key: dict[tuple[str, str], tuple[float, str, dict[str, Any]]] = {}
    for cell in cells:
        if cell.column_key not in column_set:
            raise InvalidInputError(
                f"Evidence cell column_key '{cell.column_key}' is not in declared columns."
            )
        cell_dict: dict[str, Any] = {
            "source_id": cell.source_id,
            "column_key": cell.column_key,
            "claim": cell.claim,
            "confidence": float(cell.confidence),
            "supporting_quote": cell.supporting_quote,
        }
        cell_hash = sha256_hex(canonical_json(cell_dict))
        key = (cell.source_id, cell.column_key)
        candidate_rank = (float(cell.confidence), cell_hash)
        existing = best_by_key.get(key)
        if existing is None or candidate_rank > (existing[0], existing[1]):
            best_by_key[key] = (float(cell.confidence), cell_hash, cell_dict)

    normalized_cells = [best_by_key[key][2] for key in sorted(best_by_key.keys())]
    row_count = len({str(c["source_id"]) for c in normalized_cells})
    cell_count = len(normalized_cells)
    matrix_digest = sha256_hex(
        canonical_json(
            {
                "columns": list(columns),
                "row_count": row_count,
                "cell_count": cell_count,
                "cells": normalized_cells,
            }
        )
    )
    return row_count, cell_count, matrix_digest, normalized_cells


class EvidenceMatrixRepository(SurrealStateRepository):
    """Live SurrealDB state repository for `adv_notebook_core_f07_state_f07`."""

    def __init__(self) -> None:
        super().__init__(table_name=ENTITY_TABLE, feature_id=FEATURE_ID)
