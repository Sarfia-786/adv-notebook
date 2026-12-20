"""SurrealDB repository and deterministic PCM/Opus + Silero VAD planner for R41-F29."""

from __future__ import annotations

import re
from typing import TypedDict

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from voice.multimodal.r02_multilingual_tts_r10_voice_command_mode_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

TTFA_SLA_MS = 220.0

_CODEC_PROFILES: dict[str, tuple[int, float, float]] = {
    "pcm_16khz": (6, 68.0, 4.5),
    "opus_24khz": (8, 82.0, 3.2),
    "opus_48khz": (10, 96.0, 2.8),
}

_VOICE_COMMAND_PATTERNS: tuple[tuple[str, str], ...] = (
    ("stop", "stop_playback"),
    ("pause", "pause_playback"),
    ("resume", "resume_playback"),
    ("next", "next_item"),
    ("previous", "previous_item"),
    ("repeat", "repeat_utterance"),
    ("summarize", "summarize_note"),
    ("cite", "show_citation"),
    ("bookmark", "add_bookmark"),
    ("mute", "mute_audio"),
    ("unmute", "unmute_audio"),
    ("faster", "increase_speed"),
    ("slower", "decrease_speed"),
)


class VoiceChunkPlan(TypedDict):
    chunk_count: int
    estimated_ttfa_ms: float
    ttfa_sla_met: bool
    detected_commands: list[str]
    audio_plan_sha256: str


def plan_voice_chunks(
    transcript_text: str,
    codec: str,
    vad_threshold: float,
) -> VoiceChunkPlan:
    """Deterministically plan PCM/Opus chunks, Silero VAD endpointing TTFA, and voice commands."""
    normalized = " ".join(transcript_text.split())
    words = normalized.split(" ") if normalized else []
    chunk_words, base_ttfa_ms, per_chunk_overhead_ms = _CODEC_PROFILES.get(
        codec, _CODEC_PROFILES["opus_24khz"]
    )
    chunk_count = max(1, (len(words) + chunk_words - 1) // chunk_words) if words else 1

    vad_adjustment_ms = round((vad_threshold - 0.5) * 40.0, 2)
    estimated_ttfa_ms = round(
        max(
            20.0,
            base_ttfa_ms
            + vad_adjustment_ms
            + float(min(chunk_count, 8)) * per_chunk_overhead_ms,
        ),
        2,
    )
    ttfa_sla_met = estimated_ttfa_ms < TTFA_SLA_MS

    lower_text = normalized.lower()
    detected_commands: list[str] = []
    for phrase, command_id in _VOICE_COMMAND_PATTERNS:
        if re.search(rf"\b{re.escape(phrase)}\b", lower_text):
            detected_commands.append(command_id)

    audio_plan_sha256 = sha256_hex(
        canonical_json(
            {
                "codec": codec,
                "vad_threshold": round(vad_threshold, 4),
                "chunk_count": chunk_count,
                "estimated_ttfa_ms": estimated_ttfa_ms,
                "ttfa_sla_met": ttfa_sla_met,
                "detected_commands": detected_commands,
                "transcript_sha256": sha256_hex(normalized),
            }
        )
    )

    return VoiceChunkPlan(
        chunk_count=chunk_count,
        estimated_ttfa_ms=estimated_ttfa_ms,
        ttfa_sla_met=ttfa_sla_met,
        detected_commands=detected_commands,
        audio_plan_sha256=audio_plan_sha256,
    )


class VoiceMultimodalRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F29 multilingual TTS & voice command sessions."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
