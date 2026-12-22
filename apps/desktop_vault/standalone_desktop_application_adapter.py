"""SurrealDB repository, path traversal guards, and LWW sync helpers for R41-F39."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from apps.desktop_vault.standalone_desktop_application_schema import (
    FEATURE_ID,
    TABLE_NAME,
    DesktopPendingOp,
)
from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError

_WINDOWS_ABS_RE = re.compile(r"^[a-zA-Z]:")


def validate_vault_path(vault_path: str) -> str:
    """Reject empty paths, null bytes, relative traversal ('..'), and absolute OS paths."""
    cleaned = vault_path.strip()
    if not cleaned:
        raise InvalidInputError("vault_path must not be empty.")
    if "\x00" in cleaned:
        raise InvalidInputError("vault_path must not contain null bytes.")
    normalized = cleaned.replace("\\", "/")
    if normalized.startswith("/") or _WINDOWS_ABS_RE.match(normalized):
        raise InvalidInputError(
            f"Absolute path traversal blocked for vault_path '{cleaned}'."
        )
    parts = normalized.split("/")
    if ".." in parts:
        raise InvalidInputError(
            f"Directory traversal ('..') blocked for vault_path '{cleaned}'."
        )
    return cleaned


def reconcile_ops_lww(
    existing: Sequence[dict[str, Any]],
    incoming: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Deterministic LWW/CRDT deduplication & conflict reconciliation.

    Deduplicates exact ``(vault_path, local_seq)`` keys and resolves concurrent
    ops targeting the same ``vault_path`` by highest ``local_seq`` (tie-breaking
    on ``delete`` op_type, then lexicographical ``op_id``).

    Returns ``(merged_state, conflicts_resolved)``.
    """
    winners: dict[str, dict[str, Any]] = {}
    seen_exact: set[tuple[str, int]] = set()
    conflicts_resolved = 0

    for raw in [*existing, *incoming]:
        vault_path = str(raw.get("vault_path", ""))
        local_seq = int(raw.get("local_seq", 0))
        op_type = str(raw.get("op_type", "index"))
        op_id = str(raw.get("op_id", ""))
        entry: dict[str, Any] = {
            "op_id": op_id,
            "vault_path": vault_path,
            "op_type": op_type,
            "local_seq": local_seq,
        }
        exact_key = (vault_path, local_seq)
        if exact_key in seen_exact:
            conflicts_resolved += 1
            prev_exact = winners.get(vault_path)
            if prev_exact is not None and int(prev_exact["local_seq"]) == local_seq:
                prev_rank = (
                    1 if prev_exact["op_type"] == "delete" else 0,
                    str(prev_exact["op_id"]),
                )
                cand_rank = (1 if op_type == "delete" else 0, op_id)
                if cand_rank > prev_rank:
                    winners[vault_path] = entry
            continue
        seen_exact.add(exact_key)

        current = winners.get(vault_path)
        if current is None:
            winners[vault_path] = entry
            continue

        conflicts_resolved += 1
        cur_rank = (
            int(current["local_seq"]),
            1 if current["op_type"] == "delete" else 0,
            str(current["op_id"]),
        )
        cand_rank_full = (
            local_seq,
            1 if op_type == "delete" else 0,
            op_id,
        )
        if cand_rank_full >= cur_rank:
            winners[vault_path] = entry

    merged_state = sorted(
        winners.values(),
        key=lambda op: (str(op["vault_path"]), int(op["local_seq"])),
    )
    return merged_state, conflicts_resolved


def compute_next_seq(*, last_seq: int, ops: Sequence[DesktopPendingOp]) -> int:
    """Deterministically advance desktop vault sequence monotonically."""
    max_seq = max((op.local_seq for op in ops), default=last_seq)
    return max(last_seq, max_seq)


def compute_desktop_sla_met(*, cold_launch_ms: float, idle_ram_mb: float) -> bool:
    """Evaluate whether desktop cold launch (< 1500ms) and idle RAM (< 180MB) SLAs are met."""
    return cold_launch_ms < 1500.0 and idle_ram_mb < 180.0


def compute_vault_sync_sha256(
    *,
    tenant_id: str,
    device_id: str,
    os_platform: str,
    next_seq: int,
    air_gapped_mode: bool,
    keychain_backed: bool,
    pending_ops: Sequence[dict[str, Any]],
) -> str:
    """Compute canonical SHA-256 digest of the desktop vault sync state and pending ops."""
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "device_id": device_id,
                "os_platform": os_platform,
                "next_seq": next_seq,
                "air_gapped_mode": air_gapped_mode,
                "keychain_backed": keychain_backed,
                "pending_ops": list(pending_ops),
            }
        )
    )


class DesktopVaultRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F39 standalone desktop vault sync state."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
