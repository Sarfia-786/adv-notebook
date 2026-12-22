"""SurrealDB repository and real SSML/glossary script compiler for R41-F49."""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from typing import Any

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.audio_script_studio.script_editable_multi_speaker_audio_overview_studio_schema import (
    FEATURE_ID,
    TABLE_NAME,
    ScriptTurn,
)

_EMOTION_PROSODY: dict[str, tuple[str, str]] = {
    "neutral": ("100%", "0st"),
    "curious": ("104%", "+1st"),
    "emphatic": ("96%", "+2st"),
    "calm": ("92%", "-1st"),
}
_ENGINE_RTF: dict[str, float] = {
    "kokoro_82m_cpu": 0.18,
    "dia_1_6b_metered": 0.32,
    "qwen3_tts_metered": 0.25,
}


def validate_distinct_speakers(turns: Sequence[ScriptTurn]) -> int:
    """Validate that a script has between 2 and 4 distinct hosts."""
    speakers = {turn.speaker.strip() for turn in turns if turn.speaker.strip()}
    count = len(speakers)
    if count < 2 or count > 4:
        raise InvalidInputError("Multi-speaker studio requires 2 to 4 distinct hosts.")
    return count


def _apply_glossary_ssml(escaped_line: str, glossary: dict[str, str]) -> str:
    result = escaped_line
    for term in sorted(glossary.keys(), key=len, reverse=True):
        clean_term = term.strip()
        alias = glossary[term].strip()
        if not clean_term or not alias:
            continue
        pattern = re.compile(
            rf"\b({re.escape(html.escape(clean_term))})\b", re.IGNORECASE
        )
        safe_alias = html.escape(alias, quote=True)
        result = pattern.sub(rf'<sub alias="{safe_alias}">\1</sub>', result)
    return result


def compile_audio_script_ssml(
    *,
    tts_engine: str,
    turns: Sequence[ScriptTurn | dict[str, Any]],
    pronunciation_glossary: dict[str, str],
) -> dict[str, Any]:
    """Compile multi-speaker turns + pronunciation glossary into valid XML-escaped SSML and deterministic duration estimate."""
    ssml_parts: list[str] = ["<speak>"]
    total_words = 0
    for item in turns:
        turn = item if isinstance(item, ScriptTurn) else ScriptTurn.model_validate(item)
        total_words += len(turn.line.split())
        rate, pitch = _EMOTION_PROSODY.get(turn.emotion, ("100%", "0st"))
        escaped_line = html.escape(turn.line, quote=False)
        substituted = _apply_glossary_ssml(escaped_line, pronunciation_glossary)
        safe_speaker = html.escape(turn.speaker.strip(), quote=True)
        ssml_parts.append(
            f'<voice name="{safe_speaker}"><prosody rate="{rate}" pitch="{pitch}">'
            f'{substituted}</prosody></voice><break time="250ms"/>'
        )
    ssml_parts.append("</speak>")
    compiled_ssml = "".join(ssml_parts)
    # 150 WPM baseline spoken duration + deterministic engine real-time factor
    spoken_duration_sec = round(max(1.0, (total_words / 150.0) * 60.0), 2)
    rtf = _ENGINE_RTF.get(tts_engine, 0.25)
    computed_render_sec = round(max(0.5, spoken_duration_sec * rtf), 2)
    return {
        "compiled_ssml": compiled_ssml,
        "total_words": total_words,
        "spoken_duration_sec": spoken_duration_sec,
        "computed_render_sec": computed_render_sec,
    }


def compute_audio_cache_sha256(
    *,
    tts_engine: str,
    turns: Sequence[ScriptTurn | dict[str, Any]],
    pronunciation_glossary: dict[str, str],
) -> str:
    """Compute a deterministic SHA-256 content-dedup hash over engine and compiled SSML."""
    compiled = compile_audio_script_ssml(
        tts_engine=tts_engine,
        turns=turns,
        pronunciation_glossary=pronunciation_glossary,
    )
    return sha256_hex(
        canonical_json(
            {
                "tts_engine": tts_engine,
                "compiled_ssml": compiled["compiled_ssml"],
            }
        )
    )


class AudioScriptStudioRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F49 script-editable audio overview studio."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
