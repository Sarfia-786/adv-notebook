"""Pydantic v2 schemas for R41-F49 (Script-Editable Multi-Speaker Audio Overview Studio)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F49"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_audio_script_studio_f49"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/script-editable-multi-speaker-audio-overview-studio"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/audio-script-studio"
EVENT_TYPE = "com.strataiq.r41.script_editable_multi_speaker_audio_overview_studio.v1"

TurnEmotion = Literal["neutral", "curious", "emphatic", "calm"]
TtsEngine = Literal["kokoro_82m_cpu", "dia_1_6b_metered", "qwen3_tts_metered"]
ScriptStatus = Literal["draft", "rendered", "published"]


class ScriptTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker: str = Field(min_length=1, max_length=64)
    line: str = Field(min_length=2, max_length=2000)
    emotion: TurnEmotion = "neutral"


class AudioScriptCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_title: str = Field(min_length=2, max_length=160)
    tts_engine: TtsEngine = "kokoro_82m_cpu"
    turns: list[ScriptTurn] = Field(min_length=2, max_length=200)
    pronunciation_glossary: dict[str, str] = Field(default_factory=dict)
    estimated_render_sec: float = Field(default=11.5, gt=0.0, le=300.0)


class AudioScriptUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    turns: Optional[list[ScriptTurn]] = Field(
        default=None, min_length=2, max_length=200
    )
    status_override: Optional[ScriptStatus] = None


class AudioScriptRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    episode_title: str
    tts_engine: str
    turns: list[ScriptTurn]
    pronunciation_glossary: dict[str, str]
    speaker_count: int
    estimated_render_sec: float
    render_sla_met: bool
    audio_cache_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class AudioScriptListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[AudioScriptRunResponse]
    total: int
    degraded: bool = False
