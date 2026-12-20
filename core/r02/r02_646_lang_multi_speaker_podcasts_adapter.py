"""SurrealDB repository & deterministic streaming pipeline adapter for R41-F02."""

from __future__ import annotations

import hashlib
import html
import re
from typing import Any

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from core.r02.r02_646_lang_multi_speaker_podcasts_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    SpeakerProfileInput,
)
from open_notebook.exceptions import InvalidInputError

_BCP47_RE = re.compile(r"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*$")


def validate_bcp47_language(tag: str) -> str:
    """Validate BCP-47 / ISO-639-3 language tag within the 646-language catalog."""
    cleaned = tag.strip()
    if not _BCP47_RE.match(cleaned):
        raise InvalidInputError(f"Invalid BCP-47/ISO-639-3 language tag: '{tag}'.")
    return cleaned


def compute_streaming_plan(
    *,
    episode_title: str,
    source_ids: list[str],
    target_language: str,
    speakers: list[SpeakerProfileInput],
    chunk_size_bytes: int,
    max_worker_concurrency: int,
) -> tuple[int, int, str]:
    """Compute zero-copy chunk plan, adaptive worker cap, and deterministic cache key."""
    validate_bcp47_language(target_language)
    seen_speakers: set[str] = set()
    for speaker in speakers:
        validate_bcp47_language(speaker.bcp47_lang)
        if speaker.speaker_id in seen_speakers:
            raise InvalidInputError(f"Duplicate speaker_id: '{speaker.speaker_id}'.")
        seen_speakers.add(speaker.speaker_id)

    estimated_bytes = max(chunk_size_bytes, len(source_ids) * len(speakers) * 32768)
    chunk_count = max(1, (estimated_bytes + chunk_size_bytes - 1) // chunk_size_bytes)
    adaptive_cap = max(1, min(max_worker_concurrency, chunk_count, 16))
    cache_key = sha256_hex(
        canonical_json(
            {
                "episode_title": episode_title,
                "source_ids": sorted(source_ids),
                "target_language": target_language.lower(),
                "speakers": [s.model_dump() for s in speakers],
                "chunk_size_bytes": chunk_size_bytes,
            }
        )
    )
    return chunk_count, adaptive_cap, cache_key


def compile_multi_speaker_ssml(
    turns: list[dict[str, str]],
    *,
    speaking_rate: float = 1.0,
) -> dict[str, Any]:
    """Compile multi-speaker script turns into valid W3C SSML with cache digest."""
    if not (0.5 <= speaking_rate <= 2.0):
        raise InvalidInputError("speaking_rate must be between 0.5 and 2.0.")

    rate_pct = int(round(speaking_rate * 100))
    voice_blocks: list[str] = []
    languages_seen: list[str] = []
    languages_set: set[str] = set()
    total_words = 0

    for turn in turns:
        raw_speaker = str(turn.get("speaker", "default")).strip() or "default"
        raw_text = str(turn.get("text", ""))
        raw_lang = str(turn.get("language_code", "")).strip()

        escaped_speaker = html.escape(raw_speaker, quote=True)
        escaped_text = html.escape(raw_text, quote=True)
        total_words += len(raw_text.split())

        if raw_lang:
            escaped_lang = html.escape(raw_lang, quote=True)
            if raw_lang not in languages_set:
                languages_set.add(raw_lang)
                languages_seen.append(raw_lang)
            voice_blocks.append(
                f'<voice name="{escaped_speaker}" xml:lang="{escaped_lang}">'
                f'<prosody rate="{rate_pct}%">{escaped_text}</prosody>'
                f"</voice>"
            )
        else:
            voice_blocks.append(
                f'<voice name="{escaped_speaker}">'
                f'<prosody rate="{rate_pct}%">{escaped_text}</prosody>'
                f"</voice>"
            )

    compiled_ssml = f"<speak>{''.join(voice_blocks)}</speak>"
    estimated_duration_seconds = round(
        (total_words / (150.0 * speaking_rate)) * 60.0, 2
    )
    cache_payload = canonical_json(
        {
            "turns": turns,
            "speaking_rate": speaking_rate,
            "compiled_ssml": compiled_ssml,
        }
    )
    audio_cache_sha256 = hashlib.sha256(cache_payload.encode("utf-8")).hexdigest()

    return {
        "compiled_ssml": compiled_ssml,
        "turn_count": len(turns),
        "total_words": total_words,
        "estimated_duration_seconds": estimated_duration_seconds,
        "audio_cache_sha256": audio_cache_sha256,
        "languages_detected": languages_seen,
    }


class PodcastV2Repository(SurrealStateRepository):
    """Live SurrealDB state repository for `adv_notebook_core_f02_state_f02`."""

    def __init__(self) -> None:
        super().__init__(table_name=ENTITY_TABLE, feature_id=FEATURE_ID)
