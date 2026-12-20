"""SurrealDB repository, CRDT LWW merge, R22 bitmap pre-filter & RRF planner for R41-F06."""

from __future__ import annotations

from typing import Any

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from core.r11.r11_crdt_multiplayer_research_notes_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    NoteBlockOp,
)


def merge_and_rank_crdt_blocks(
    *,
    existing_blocks: dict[str, dict[str, Any]],
    incoming_ops: list[NoteBlockOp],
    allowed_acl_bitmaps: list[str],
    rrf_k: int = 60,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], int, int, str]:
    """Apply LWW-Element-Set CRDT merge, R22 pre-filter bitmap intersection, and RRF ranking.

    Returns `(merged_map, ranked_blocks, lamport_clock, filtered_out_count, state_digest)`.
    """
    allowed = set(allowed_acl_bitmaps)
    merged: dict[str, dict[str, Any]] = {k: dict(v) for k, v in existing_blocks.items()}
    max_ts = max((int(v.get("lamport_ts", 0)) for v in merged.values()), default=0)

    for op in incoming_ops:
        max_ts = max(max_ts, op.lamport_ts)
        candidate = {
            "block_id": op.block_id,
            "actor_id": op.actor_id,
            "lamport_ts": op.lamport_ts,
            "content": op.content,
            "lexical_rank": op.lexical_rank,
            "vector_rank": op.vector_rank,
            "acl_bitmap_id": op.acl_bitmap_id,
            "content_sha256": sha256_hex(op.content),
        }
        prev = merged.get(op.block_id)
        if prev is None:
            merged[op.block_id] = candidate
        else:
            prev_key = (
                int(prev["lamport_ts"]),
                str(prev["actor_id"]),
                str(prev["content_sha256"]),
            )
            cand_key = (op.lamport_ts, op.actor_id, str(candidate["content_sha256"]))
            if cand_key >= prev_key:
                merged[op.block_id] = candidate

    filtered_out = 0
    ranked: list[dict[str, Any]] = []
    for block in merged.values():
        if str(block.get("acl_bitmap_id")) not in allowed:
            filtered_out += 1
            continue
        rrf_score = round(
            (1.0 / (rrf_k + int(block["lexical_rank"])))
            + (1.0 / (rrf_k + int(block["vector_rank"]))),
            6,
        )
        ranked.append({**block, "rrf_score": rrf_score})

    ranked.sort(key=lambda b: (-float(b["rrf_score"]), str(b["block_id"])))
    lamport_clock = max_ts + 1
    digest = sha256_hex(canonical_json({"lamport": lamport_clock, "blocks": ranked}))
    return merged, ranked, lamport_clock, filtered_out, digest


class CrdtNotesRepository(SurrealStateRepository):
    """Live SurrealDB state repository for `adv_notebook_core_f06_state_f06`."""

    def __init__(self) -> None:
        super().__init__(table_name=ENTITY_TABLE, feature_id=FEATURE_ID)
