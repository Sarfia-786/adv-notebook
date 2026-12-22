"""Pydantic v2 schemas for R41-F51 (Multilingual 646-Language Dubbed Audio Briefs)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F51"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_multilingual_dubs_f51"
CANONICAL_ROUTE = "/api/v2/adv_notebook/multilingual-646-language-dubbed-audio-briefs"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f51-multilingual-dubs"
EVENT_TYPE = "com.strataiq.r41.multilingual_646_language_dubbed_audio_briefs.v1"

TtsEngine = Literal["kokoro_82m_cpu", "dia_1_6b", "qwen3_tts_1_7b"]
DubStatus = Literal["queued", "synthesized", "published", "failed"]


class DubScriptSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_id: str = Field(min_length=1, max_length=64)
    speaker: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=4000)


class MultilingualDubCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brief_title: str = Field(min_length=2, max_length=160)
    source_language: str = Field(min_length=2, max_length=32)
    target_languages: list[str] = Field(min_length=1, max_length=20)
    tts_engine: TtsEngine = "kokoro_82m_cpu"
    voice_profile: str = Field(
        default="neutral_broadcast_v1", min_length=1, max_length=64
    )
    voice_clone_requested: bool = False
    voice_consent_token: Optional[str] = Field(default=None, max_length=512)
    consent_subject_id: Optional[str] = Field(default=None, max_length=128)
    pinned_glossary: dict[str, str] = Field(default_factory=dict)
    source_script_segments: list[DubScriptSegment] = Field(min_length=1, max_length=200)


class MultilingualDubUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    target_languages: Optional[list[str]] = Field(
        default=None, min_length=1, max_length=20
    )
    tts_engine: Optional[TtsEngine] = None
    voice_profile: Optional[str] = Field(default=None, min_length=1, max_length=64)
    pinned_glossary: Optional[dict[str, str]] = None
    source_script_segments: Optional[list[DubScriptSegment]] = Field(
        default=None, min_length=1, max_length=200
    )
    status_override: Optional[DubStatus] = None


class VerifyConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    voice_consent_token: Optional[str] = Field(default=None, max_length=512)
    consent_subject_id: Optional[str] = Field(default=None, max_length=128)
    consent_receipt_sha256: Optional[str] = Field(default=None, max_length=128)


class VerifyConsentResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    voice_clone_requested: bool
    consent_required: bool
    consent_verified: bool
    consent_subject_id: Optional[str] = None
    consent_receipt_sha256: Optional[str] = None
    reason: str


class MultilingualDubRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    brief_title: str
    source_language: str
    target_languages: list[str]
    tts_engine: str
    voice_profile: str
    voice_clone_requested: bool
    consent_subject_id: Optional[str] = None
    consent_receipt_sha256: Optional[str] = None
    pinned_glossary: dict[str, str]
    source_script_segments: list[DubScriptSegment]
    glossary_hits: int
    drift_prevented_count: int
    compiled_ssml: str
    total_words: int
    estimated_dub_sec: float
    dub_sla_met: bool
    dub_cache_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class MultilingualDubListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[MultilingualDubRunResponse]
    total: int
    degraded: bool = False
