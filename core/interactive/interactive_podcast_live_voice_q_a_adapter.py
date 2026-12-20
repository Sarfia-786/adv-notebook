"""SurrealDB repository adapter and CRDT reconciliation for R41-F03 Voice Q&A."""

from __future__ import annotations

from typing import Any

from core.interactive.interactive_podcast_live_voice_q_a_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    VoiceTurnDelta,
)
from core.prod_kernel import (
    DEFAULT_CONNECT_TIMEOUT_MS,
    DEFAULT_SYNC_TIMEOUT_MS,
    GENESIS_CHECKSUM,
    SurrealStateRepository,
    canonical_json,
    sha256_hex,
)


class VoiceQARepository(SurrealStateRepository):
    """Live SurrealDB state repository for R41-F03 Voice Q&A sessions."""

    def __init__(
        self,
        *,
        connect_timeout_ms: int = DEFAULT_CONNECT_TIMEOUT_MS,
        sync_timeout_ms: int = DEFAULT_SYNC_TIMEOUT_MS,
        max_retries: int = 3,
    ) -> None:
        super().__init__(
            table_name=ENTITY_TABLE,
            feature_id=FEATURE_ID,
            connect_timeout_ms=connect_timeout_ms,
            sync_timeout_ms=sync_timeout_ms,
            max_retries=max_retries,
        )


def merge_vector_clocks(
    base: dict[str, int], incoming: dict[str, int]
) -> dict[str, int]:
    """Return the element-wise maximum of two vector clocks, sorted by actor key."""
    merged: dict[str, int] = {str(actor): int(ts) for actor, ts in base.items()}
    for actor, ts in incoming.items():
        key = str(actor)
        val = int(ts)
        existing = merged.get(key)
        if existing is None or val > existing:
            merged[key] = val
    return dict(sorted(merged.items()))


def _normalize_turn(turn: dict[str, Any] | VoiceTurnDelta) -> dict[str, Any]:
    if isinstance(turn, VoiceTurnDelta):
        raw_vc = turn.vector_clock
        actor_id = turn.actor_id
        lamport_ts = turn.lamport_ts
        utterance = turn.utterance
        interrupt_ms = turn.interrupt_ms
    else:
        raw_vc = turn.get("vector_clock") or {}
        actor_id = str(turn["actor_id"])
        lamport_ts = int(turn["lamport_ts"])
        utterance = str(turn["utterance"])
        raw_interrupt = turn.get("interrupt_ms")
        interrupt_ms = int(raw_interrupt) if raw_interrupt is not None else None

    normalized_vc = {str(k): int(v) for k, v in sorted(raw_vc.items())}
    return {
        "actor_id": actor_id,
        "lamport_ts": lamport_ts,
        "vector_clock": normalized_vc,
        "utterance": utterance,
        "interrupt_ms": interrupt_ms,
    }


def reconcile_deltas(
    existing_turns: list[dict[str, Any]],
    incoming: list[VoiceTurnDelta],
    compaction_threshold: int,
    *,
    prior_compacted_count: int = 0,
    prior_snapshot_digest: str = GENESIS_CHECKSUM,
    force_compact: bool = False,
) -> tuple[list[dict[str, Any]], int, dict[str, int], int, str]:
    """Deterministically merge, deduplicate, order, and compact voice turn deltas.

    Ordering key: ``(lamport_ts, actor_id, sha256_hex(utterance))``.
    Deduplication key: ``(actor_id, lamport_ts, utterance)``.
    """
    deduped: dict[tuple[str, int, str], dict[str, Any]] = {}
    merged_vc: dict[str, int] = {}
    max_lamport = 0
    has_turns = False

    combined: list[dict[str, Any]] = [_normalize_turn(t) for t in existing_turns] + [
        _normalize_turn(d) for d in incoming
    ]

    for turn in combined:
        has_turns = True
        actor_id = str(turn["actor_id"])
        lamport_ts = int(turn["lamport_ts"])
        utterance = str(turn["utterance"])
        turn_vc: dict[str, int] = turn["vector_clock"]

        if lamport_ts > max_lamport:
            max_lamport = lamport_ts
        merged_vc = merge_vector_clocks(merged_vc, turn_vc)

        dedup_key = (actor_id, lamport_ts, utterance)
        existing_entry = deduped.get(dedup_key)
        if existing_entry is None:
            deduped[dedup_key] = turn
        else:
            existing_entry["vector_clock"] = merge_vector_clocks(
                existing_entry["vector_clock"], turn_vc
            )
            if (
                existing_entry["interrupt_ms"] is None
                and turn["interrupt_ms"] is not None
            ):
                existing_entry["interrupt_ms"] = turn["interrupt_ms"]

    ordered_turns = sorted(
        deduped.values(),
        key=lambda item: (
            int(item["lamport_ts"]),
            str(item["actor_id"]),
            sha256_hex(str(item["utterance"])),
        ),
    )

    lamport_clock = (max_lamport + 1) if has_turns else 0
    compacted_count = prior_compacted_count

    if len(ordered_turns) > compaction_threshold:
        overflow = len(ordered_turns) - compaction_threshold
        compacted_slice = ordered_turns[:overflow]
        retained_turns = ordered_turns[overflow:]
        compacted_count = prior_compacted_count + len(compacted_slice)
        snapshot_digest = sha256_hex(
            canonical_json(
                {
                    "previous_digest": prior_snapshot_digest,
                    "compacted_turns": compacted_slice,
                    "compacted_count": compacted_count,
                }
            )
        )
    elif force_compact and len(ordered_turns) > 1:
        compacted_slice = ordered_turns[:-1]
        retained_turns = ordered_turns[-1:]
        compacted_count = prior_compacted_count + len(compacted_slice)
        snapshot_digest = sha256_hex(
            canonical_json(
                {
                    "previous_digest": prior_snapshot_digest,
                    "compacted_turns": compacted_slice,
                    "compacted_count": compacted_count,
                }
            )
        )
    else:
        retained_turns = ordered_turns
        snapshot_digest = sha256_hex(
            canonical_json(
                {
                    "previous_digest": prior_snapshot_digest,
                    "retained_turns": retained_turns,
                    "compacted_count": compacted_count,
                }
            )
        )

    return (
        retained_turns,
        lamport_clock,
        merged_vc,
        compacted_count,
        snapshot_digest,
    )
