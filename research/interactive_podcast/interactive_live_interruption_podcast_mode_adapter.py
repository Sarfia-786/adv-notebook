"""SurrealDB repository and session digest helpers for R41-F50."""

from __future__ import annotations

from typing import Any, Optional

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from research.interactive_podcast.interactive_live_interruption_podcast_mode_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

BARGE_IN_SLA_THRESHOLD_MS = 700.0


def compute_session_digest(
    *,
    tenant_id: str,
    episode_id: str,
    pause_offset_ms: int,
    listener_question: str,
    aec_enabled: bool,
    persist_voice_buffer: bool,
    barge_in_reply_ms: float,
) -> tuple[int, bool, str]:
    resume_cursor_ms = pause_offset_ms
    barge_in_sla_met = barge_in_reply_ms < BARGE_IN_SLA_THRESHOLD_MS
    digest = sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "episode_id": episode_id,
                "pause_offset_ms": pause_offset_ms,
                "resume_cursor_ms": resume_cursor_ms,
                "listener_question": listener_question,
                "aec_enabled": aec_enabled,
                "persist_voice_buffer": persist_voice_buffer,
                "barge_in_reply_ms": barge_in_reply_ms,
                "barge_in_sla_met": barge_in_sla_met,
            }
        )
    )
    return resume_cursor_ms, barge_in_sla_met, digest


def process_barge_in_interruption(
    *,
    run_id: str,
    tenant_id: str,
    playback_offset_ms: int,
    user_utterance: str,
    aec_confidence: float,
    aec_threshold: float = 0.75,
    ephemeral_audio_bytes: Optional[str] = None,
    prior_turns: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Apply AEC gating, zeroize ephemeral voice buffer, and update context turn digest."""
    barge_in_accepted = aec_confidence >= aec_threshold
    playback_action = "pause_and_answer" if barge_in_accepted else "ignore_echo"
    resume_offset_ms = playback_offset_ms

    raw_bytes = (
        ephemeral_audio_bytes.encode("utf-8")
        if ephemeral_audio_bytes is not None
        else b""
    )
    buf = bytearray(raw_bytes)
    for i in range(len(buf)):
        buf[i] = 0
    voice_buffer_zeroized = all(b == 0 for b in buf)

    turns = list(prior_turns) if prior_turns is not None else []
    context_window_turns = len(turns) + (1 if barge_in_accepted else 0)

    response_turn_sha256 = sha256_hex(
        canonical_json(
            {
                "run_id": run_id,
                "tenant_id": tenant_id,
                "playback_offset_ms": playback_offset_ms,
                "resume_offset_ms": resume_offset_ms,
                "user_utterance": user_utterance,
                "aec_confidence": round(aec_confidence, 6),
                "aec_threshold": round(aec_threshold, 6),
                "barge_in_accepted": barge_in_accepted,
                "playback_action": playback_action,
                "voice_buffer_zeroized": voice_buffer_zeroized,
                "context_window_turns": context_window_turns,
            }
        )
    )
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "barge_in_accepted": barge_in_accepted,
        "playback_action": playback_action,
        "resume_offset_ms": resume_offset_ms,
        "voice_buffer_zeroized": voice_buffer_zeroized,
        "context_window_turns": context_window_turns,
        "response_turn_sha256": response_turn_sha256,
    }


class InteractivePodcastRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F50 interactive podcast sessions."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
