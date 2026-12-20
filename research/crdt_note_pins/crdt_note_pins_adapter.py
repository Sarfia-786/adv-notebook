"""SurrealDB repository and deterministic LWW-Element-Map CRDT engine for R41-F63."""

from __future__ import annotations

import json
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.crdt_note_pins.crdt_note_pins_schema import (
    FEATURE_ID,
    TABLE_NAME,
    CrdtNoteOp,
)


def merge_crdt_note_pins(
    *,
    run_id: str,
    tenant_id: str,
    local_ops: list[CrdtNoteOp],
    remote_ops: list[CrdtNoteOp],
) -> dict[str, Any]:
    """Deterministic commutative LWW-Element-Map merge ordered by (lamport_ts, actor_id)."""
    winners: dict[str, CrdtNoteOp] = {}
    actors: set[str] = set()
    vector_clock: dict[str, int] = {}

    for op in [*local_ops, *remote_ops]:
        actors.add(op.actor_id)
        prev_ts = vector_clock.get(op.actor_id)
        if prev_ts is None or op.lamport_ts > prev_ts:
            vector_clock[op.actor_id] = op.lamport_ts

        current = winners.get(op.note_id)
        if current is None or (
            op.lamport_ts,
            op.actor_id,
            op.content,
            op.pinned,
        ) > (
            current.lamport_ts,
            current.actor_id,
            current.content,
            current.pinned,
        ):
            winners[op.note_id] = op

    merged_notes: dict[str, dict[str, Any]] = {
        note_id: winners[note_id].model_dump(mode="json") for note_id in sorted(winners)
    }
    pinned_note_ids = [
        note_id for note_id, note in merged_notes.items() if bool(note.get("pinned"))
    ]
    actor_attributions = sorted(actors)
    ordered_clock = {actor: vector_clock[actor] for actor in sorted(vector_clock)}

    snapshot_sha256 = sha256_hex(
        json.dumps(
            {
                "merged_notes": merged_notes,
                "pinned_note_ids": pinned_note_ids,
                "actor_attributions": actor_attributions,
                "vector_clock": ordered_clock,
            },
            sort_keys=True,
        )
    )

    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "merged_notes": merged_notes,
        "pinned_note_ids": pinned_note_ids,
        "actor_attributions": actor_attributions,
        "vector_clock": ordered_clock,
        "snapshot_sha256": snapshot_sha256,
    }


class CrdtNotePinsRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F63."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
