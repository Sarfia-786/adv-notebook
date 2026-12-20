"""SurrealDB repository, SSRF validation, and LWW cursor sync helpers for R41-F34."""

from __future__ import annotations

import ipaddress
from collections.abc import Sequence
from typing import Any, Optional
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from mobile.pwa.offline_first_responsive_pwa_push_alerts_schema import (
    FEATURE_ID,
    TABLE_NAME,
    OfflineMutationItem,
)
from open_notebook.exceptions import InvalidInputError

_BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})


def validate_push_endpoint_url(url: Optional[str]) -> Optional[str]:
    """Validate optional Web Push endpoint URL and block SSRF targets."""
    if url is None:
        return None
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.hostname:
        raise InvalidInputError("push_endpoint_url must be a valid https:// URL.")
    host = parsed.hostname.lower().rstrip(".")
    if host in _BLOCKED_HOSTS or host.endswith((".local", ".internal", ".localhost")):
        raise InvalidInputError(f"SSRF blocked for push_endpoint_url host '{host}'.")
    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
        ):
            raise InvalidInputError(
                f"SSRF blocked for non-public IP '{host}' in push_endpoint_url."
            )
    except ValueError:
        pass
    return cleaned


def reconcile_mutations_lww(
    existing: Sequence[dict[str, Any]],
    incoming: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Deterministic LWW/CRDT deduplication & conflict reconciliation.

    Deduplicates exact ``(entity_id, client_seq)`` keys and resolves concurrent
    writes to the same ``entity_id`` by highest ``client_seq`` (tie-breaking on
    ``delete`` op, then lexicographical ``mutation_id``).

    Returns ``(merged_state, conflicts_resolved)``.
    """
    winners: dict[str, dict[str, Any]] = {}
    seen_exact: set[tuple[str, int]] = set()
    conflicts_resolved = 0

    for raw in [*existing, *incoming]:
        entity_id = str(raw.get("entity_id", ""))
        client_seq = int(raw.get("client_seq", 0))
        op = str(raw.get("op", "upsert"))
        mutation_id = str(raw.get("mutation_id", ""))
        entry: dict[str, Any] = {
            "mutation_id": mutation_id,
            "entity_id": entity_id,
            "op": op,
            "client_seq": client_seq,
        }
        exact_key = (entity_id, client_seq)
        if exact_key in seen_exact:
            conflicts_resolved += 1
            prev_exact = winners.get(entity_id)
            if prev_exact is not None and int(prev_exact["client_seq"]) == client_seq:
                prev_rank = (
                    1 if prev_exact["op"] == "delete" else 0,
                    str(prev_exact["mutation_id"]),
                )
                cand_rank = (1 if op == "delete" else 0, mutation_id)
                if cand_rank > prev_rank:
                    winners[entity_id] = entry
            continue
        seen_exact.add(exact_key)

        current = winners.get(entity_id)
        if current is None:
            winners[entity_id] = entry
            continue

        conflicts_resolved += 1
        cur_rank = (
            int(current["client_seq"]),
            1 if current["op"] == "delete" else 0,
            str(current["mutation_id"]),
        )
        cand_rank_full = (
            client_seq,
            1 if op == "delete" else 0,
            mutation_id,
        )
        if cand_rank_full >= cur_rank:
            winners[entity_id] = entry

    merged_state = sorted(
        winners.values(),
        key=lambda m: (str(m["entity_id"]), int(m["client_seq"])),
    )
    return merged_state, conflicts_resolved


def compute_next_cursor(
    *, last_cursor: int, mutations: Sequence[OfflineMutationItem]
) -> int:
    """Deterministically advance sync cursor to the max client sequence."""
    max_seq = max((m.client_seq for m in mutations), default=last_cursor)
    return max(last_cursor, max_seq)


def compute_pwa_sla_met(lighthouse_score: int) -> bool:
    """Evaluate whether the Lighthouse score meets the >= 95 PWA SLA."""
    return lighthouse_score >= 95


def compute_cursor_digest(
    *,
    tenant_id: str,
    device_id: str,
    storage_engine: str,
    next_cursor: int,
    mutations: Sequence[dict[str, Any]],
) -> str:
    """Compute canonical SHA-256 digest of the sync cursor state and queued mutations."""
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "device_id": device_id,
                "storage_engine": storage_engine,
                "next_cursor": next_cursor,
                "mutations": list(mutations),
            }
        )
    )


class PwaSyncRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F34 offline-first PWA sync cursors."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
