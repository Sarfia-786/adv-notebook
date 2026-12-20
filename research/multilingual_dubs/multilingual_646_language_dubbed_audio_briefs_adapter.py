"""SurrealDB repository and real transcreation/SSML/consent helpers for R41-F51."""

from __future__ import annotations

import hmac
import html
import re
from collections.abc import Sequence
from typing import Any, Optional

from api.auth_guard import get_validated_signing_secret
from core.prod_kernel import (
    SurrealStateRepository,
    canonical_json,
    hmac_sha256_hex,
    sha256_hex,
)
from open_notebook.exceptions import InvalidInputError
from research.multilingual_dubs.multilingual_646_language_dubbed_audio_briefs_schema import (
    FEATURE_ID,
    TABLE_NAME,
    DubScriptSegment,
)

BCP47_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-[A-Z]{2}|-[0-9]{3})?$")

ENGINE_RTF: dict[str, float] = {
    "kokoro_82m_cpu": 0.06,
    "dia_1_6b": 0.14,
    "qwen3_tts_1_7b": 0.16,
}

DUB_SLA_SECONDS = 30.0


def validate_language_code(code: str, *, field_name: str = "language") -> str:
    """Validate a single BCP-47 / ISO-639 language code."""
    cleaned = code.strip()
    if not BCP47_RE.match(cleaned):
        raise InvalidInputError(
            f"Invalid BCP-47 / ISO-639 code for {field_name}: '{code}'."
        )
    return cleaned


def validate_language_pair(
    source_language: str, target_languages: Sequence[str]
) -> tuple[str, list[str]]:
    """Validate source_language and 1..20 unique target_languages."""
    clean_source = validate_language_code(source_language, field_name="source_language")
    if not target_languages or len(target_languages) > 20:
        raise InvalidInputError(
            "target_languages must contain between 1 and 20 language codes."
        )
    validated_targets: list[str] = []
    seen: set[str] = set()
    for lang in target_languages:
        cleaned = validate_language_code(lang, field_name="target_languages")
        if cleaned in seen:
            raise InvalidInputError(
                f"Duplicate target language '{cleaned}' is not allowed."
            )
        seen.add(cleaned)
        validated_targets.append(cleaned)
    return clean_source, validated_targets


def compute_consent_receipt_sha256(
    *,
    tenant_id: str,
    voice_consent_token: str,
    consent_subject_id: str,
    voice_profile: str,
    source_language: str,
    target_languages: Sequence[str],
    signing_secret: Optional[bytes] = None,
) -> str:
    """Compute fail-closed HMAC-SHA256 receipt for R22 voice-clone consent."""
    key = (
        signing_secret if signing_secret is not None else get_validated_signing_secret()
    )
    material = canonical_json(
        {
            "tenant_id": tenant_id,
            "voice_consent_token": voice_consent_token,
            "consent_subject_id": consent_subject_id,
            "voice_profile": voice_profile,
            "source_language": source_language,
            "target_languages": sorted(target_languages),
        }
    )
    return hmac_sha256_hex(key, material)


def validate_and_sign_voice_consent(
    *,
    tenant_id: str,
    voice_clone_requested: bool,
    voice_consent_token: Optional[str],
    consent_subject_id: Optional[str],
    voice_profile: str,
    source_language: str,
    target_languages: Sequence[str],
) -> tuple[Optional[str], Optional[str]]:
    """Enforce R22 voice-clone consent; returns (clean_subject_id, consent_receipt_sha256)."""
    if not voice_clone_requested:
        return None, None
    clean_token = (voice_consent_token or "").strip()
    clean_subject = (consent_subject_id or "").strip()
    if not clean_token or not clean_subject:
        raise InvalidInputError(
            "R22 voice-clone consent requires non-empty voice_consent_token "
            "and consent_subject_id when voice_clone_requested is true."
        )
    receipt = compute_consent_receipt_sha256(
        tenant_id=tenant_id,
        voice_consent_token=clean_token,
        consent_subject_id=clean_subject,
        voice_profile=voice_profile,
        source_language=source_language,
        target_languages=target_languages,
    )
    return clean_subject, receipt


def verify_consent_receipt(
    *,
    stored_receipt_sha256: str,
    tenant_id: str,
    voice_consent_token: str,
    consent_subject_id: str,
    voice_profile: str,
    source_language: str,
    target_languages: Sequence[str],
    signing_secret: Optional[bytes] = None,
) -> tuple[bool, str]:
    """Verify consent_receipt_sha256 using constant-time hmac.compare_digest."""
    expected = compute_consent_receipt_sha256(
        tenant_id=tenant_id,
        voice_consent_token=voice_consent_token,
        consent_subject_id=consent_subject_id,
        voice_profile=voice_profile,
        source_language=source_language,
        target_languages=target_languages,
        signing_secret=signing_secret,
    )
    ok = hmac.compare_digest(expected, stored_receipt_sha256)
    return ok, expected


def _apply_pinned_glossary(
    escaped_text: str, glossary: dict[str, str]
) -> tuple[str, int, set[str]]:
    """Apply pinned glossary terms with word-boundary matching to prevent jargon drift."""
    result = escaped_text
    total_hits = 0
    hit_terms: set[str] = set()
    for term in sorted(glossary.keys(), key=len, reverse=True):
        clean_term = term.strip()
        alias = glossary[term].strip()
        if not clean_term or not alias:
            continue
        pattern = re.compile(
            rf"\b({re.escape(html.escape(clean_term))})\b", re.IGNORECASE
        )
        safe_alias = html.escape(alias, quote=True)
        result, count = pattern.subn(rf'<sub alias="{safe_alias}">\1</sub>', result)
        if count > 0:
            total_hits += count
            hit_terms.add(clean_term.lower())
    return result, total_hits, hit_terms


def compile_multilingual_dub_ssml(
    *,
    source_language: str,
    target_languages: Sequence[str],
    tts_engine: str,
    pinned_glossary: dict[str, str],
    source_script_segments: Sequence[DubScriptSegment | dict[str, Any]],
) -> dict[str, Any]:
    """Compile segments with pinned glossary into XML-escaped SSML and server-derived timing."""
    ssml_parts: list[str] = [
        f'<speak xml:lang="{html.escape(source_language, quote=True)}">'
    ]
    total_words = 0
    glossary_hits = 0
    distinct_terms_hit: set[str] = set()

    for item in source_script_segments:
        seg = (
            item
            if isinstance(item, DubScriptSegment)
            else DubScriptSegment.model_validate(item)
        )
        total_words += len(seg.text.split())
        escaped_text = html.escape(seg.text, quote=False)
        substituted, seg_hits, seg_terms = _apply_pinned_glossary(
            escaped_text, pinned_glossary
        )
        glossary_hits += seg_hits
        distinct_terms_hit.update(seg_terms)
        safe_speaker = html.escape(seg.speaker.strip(), quote=True)
        safe_seg_id = html.escape(seg.segment_id.strip(), quote=True)
        ssml_parts.append(
            f'<voice name="{safe_speaker}"><p id="{safe_seg_id}">'
            f'{substituted}</p></voice><break time="200ms"/>'
        )
    ssml_parts.append("</speak>")
    compiled_ssml = "".join(ssml_parts)

    # 150 WPM baseline spoken duration scaled by target language count and engine RTF
    spoken_duration_sec = max(1.0, (total_words / 150.0) * 60.0)
    rtf = ENGINE_RTF.get(tts_engine, 0.16)
    estimated_dub_sec = round(
        max(0.1, spoken_duration_sec * len(target_languages) * rtf), 2
    )
    dub_sla_met = estimated_dub_sec < DUB_SLA_SECONDS

    return {
        "compiled_ssml": compiled_ssml,
        "glossary_hits": glossary_hits,
        "drift_prevented_count": len(distinct_terms_hit),
        "total_words": total_words,
        "estimated_dub_sec": estimated_dub_sec,
        "dub_sla_met": dub_sla_met,
    }


def compute_dub_cache_sha256(
    *,
    source_language: str,
    target_languages: Sequence[str],
    voice_profile: str,
    pinned_glossary: dict[str, str],
    source_script_segments: Sequence[DubScriptSegment | dict[str, Any]],
) -> str:
    """Compute deterministic SHA-256 cache key over canonical dub inputs."""
    normalized_segments = [
        (
            seg.model_dump()
            if isinstance(seg, DubScriptSegment)
            else DubScriptSegment.model_validate(seg).model_dump()
        )
        for seg in source_script_segments
    ]
    return sha256_hex(
        canonical_json(
            {
                "source_language": source_language,
                "target_languages": sorted(target_languages),
                "voice_profile": voice_profile,
                "pinned_glossary": dict(sorted(pinned_glossary.items())),
                "source_script_segments": normalized_segments,
            }
        )
    )


class MultilingualDubsRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F51 multilingual 646-language dubbed audio briefs."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
