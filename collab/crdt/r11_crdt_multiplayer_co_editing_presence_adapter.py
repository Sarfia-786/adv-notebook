"""SurrealDB repository and Yjs-compatible vector-clock merge helpers for R41-F22."""

from __future__ import annotations

from typing import Any, Optional

from collab.crdt.r11_crdt_multiplayer_co_editing_presence_schema import (
    FEATURE_ID,
    TABLE_NAME,
)
from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex


def merge_state_vectors(
    base: dict[str, int],
    incoming: dict[str, int],
    ops: list[dict[str, Any]],
) -> dict[str, int]:
    """Commutative, associative, idempotent vector-clock join (lattice max)."""
    merged: dict[str, int] = {k: max(0, int(v)) for k, v in base.items()}
    for peer, clock in incoming.items():
        val = max(0, int(clock))
        merged[peer] = max(merged.get(peer, 0), val)
    for op in ops:
        peer = str(op.get("peer_id", ""))
        clock = max(0, int(op.get("clock", 0)))
        if peer:
            merged[peer] = max(merged.get(peer, 0), clock)
    return dict(sorted(merged.items()))


def compute_crdt_snapshot_digest(
    *,
    room_id: str,
    document_id: str,
    merged_state_vector: dict[str, int],
    op_ids: list[str],
) -> str:
    return sha256_hex(
        canonical_json(
            {
                "room_id": room_id,
                "document_id": document_id,
                "merged_state_vector": merged_state_vector,
                "op_ids": sorted(set(op_ids)),
            }
        )
    )


def merge_crdt_lww_state(
    *,
    local_state: dict[str, dict[str, Any]],
    remote_ops: list[dict[str, Any]],
    local_vector_clock: Optional[dict[str, int]] = None,
    remote_vector_clock: Optional[dict[str, int]] = None,
) -> dict[str, Any]:
    """Merge an LWW-Element-Map CRDT with componentwise vector-clock max.

    Uses deterministic total order `(lamport_ts, actor_id)` for tie-breaking so
    concurrent edits converge identically regardless of delivery order.
    """
    state: dict[str, dict[str, Any]] = {}
    for key, raw_entry in local_state.items():
        if isinstance(raw_entry, dict):
            state[str(key)] = {
                "value": raw_entry.get("value"),
                "actor_id": str(raw_entry.get("actor_id", "")),
                "lamport_ts": max(0, int(raw_entry.get("lamport_ts", 0))),
            }

    merged_clock: dict[str, int] = {
        str(k): max(0, int(v)) for k, v in (local_vector_clock or {}).items()
    }
    for actor, ts in (remote_vector_clock or {}).items():
        actor_key = str(actor)
        merged_clock[actor_key] = max(merged_clock.get(actor_key, 0), max(0, int(ts)))

    applied_ops = 0
    conflicts_resolved = 0

    for op in remote_ops:
        key = str(op.get("key", ""))
        if not key:
            continue
        actor_id = str(op.get("actor_id", ""))
        lamport_ts = max(0, int(op.get("lamport_ts", 0)))
        value = op.get("value")

        if actor_id:
            merged_clock[actor_id] = max(merged_clock.get(actor_id, 0), lamport_ts)

        incoming_rank = (lamport_ts, actor_id)
        existing = state.get(key)
        if existing is None:
            state[key] = {
                "value": value,
                "actor_id": actor_id,
                "lamport_ts": lamport_ts,
            }
            applied_ops += 1
            continue

        existing_rank = (
            int(existing.get("lamport_ts", 0)),
            str(existing.get("actor_id", "")),
        )
        if incoming_rank > existing_rank:
            state[key] = {
                "value": value,
                "actor_id": actor_id,
                "lamport_ts": lamport_ts,
            }
            applied_ops += 1
            conflicts_resolved += 1
        elif incoming_rank < existing_rank:
            conflicts_resolved += 1

    merged_state = dict(sorted(state.items()))
    merged_vector_clock = dict(sorted(merged_clock.items()))
    state_vector_sha256 = sha256_hex(
        canonical_json(
            {
                "merged_state": merged_state,
                "merged_vector_clock": merged_vector_clock,
            }
        )
    )

    return {
        "merged_state": merged_state,
        "merged_vector_clock": merged_vector_clock,
        "applied_ops": applied_ops,
        "conflicts_resolved": conflicts_resolved,
        "state_vector_sha256": state_vector_sha256,
    }


class CollabCrdtRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F22 CRDT co-editing & presence snapshots."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
