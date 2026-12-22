"""Pydantic v2 contract schemas for R41-F29 (R02 Multilingual TTS & R10 Voice Command Mode)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F29"
CONTRACT_VERSION = "contracts.audio.tts.http.v1"
TABLE_NAME = "adv_notebook_audio_media_sessions_f29"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r02-multilingual-tts-r10-voice-command-mode"
ALIAS_ROUTE = "/api/v2/adv_notebook/voice-multimodal"
EVENT_TYPE = "com.strataiq.r41.r02_multilingual_tts_r10_voice_command_mode.v1"

AudioCodec = Literal["pcm_16khz", "opus_24khz", "opus_48khz"]
VoiceSessionStatus = Literal["streaming", "paused", "completed"]


class VoiceSessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_name: str = Field(min_length=1, max_length=120)
    locale: str = Field(default="en-US", min_length=2, max_length=16)
    codec: AudioCodec = "opus_24khz"
    vad_threshold: float = Field(default=0.55, ge=0.1, le=0.95)
    transcript_text: str = Field(min_length=1, max_length=8000)
    command_mode_enabled: bool = True


class VoiceSessionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    locale: Optional[str] = Field(default=None, min_length=2, max_length=16)
    vad_threshold: Optional[float] = Field(default=None, ge=0.1, le=0.95)
    command_mode_enabled: Optional[bool] = None
    status_override: Optional[VoiceSessionStatus] = None


class VoiceSessionRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    session_name: str
    locale: str
    codec: str
    vad_threshold: float
    command_mode_enabled: bool
    chunk_count: int
    estimated_ttfa_ms: float
    ttfa_sla_met: bool
    detected_commands: list[str]
    audio_plan_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class VoiceSessionListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[VoiceSessionRunResponse]
    total: int
    degraded: bool = False
