"""Pydantic v2 schemas for R41-F50 (Interactive Live-Interruption Podcast Mode)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F50"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_interactive_podcast_f50"
CANONICAL_ROUTE = "/api/v2/adv_notebook/interactive-live-interruption-podcast-mode"
ALIAS_ROUTE = "/api/v2/adv_notebook/interactive-podcast"
EVENT_TYPE = "com.strataiq.r41.interactive_live_interruption_podcast_mode.v1"

PodcastSessionStatus = Literal["live_qa", "resumed", "ended"]


class InteractivePodcastCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: str = Field(min_length=2, max_length=120)
    pause_offset_ms: int = Field(ge=0, le=36000000)
    listener_question: str = Field(min_length=3, max_length=1000)
    aec_enabled: bool = True
    persist_voice_buffer: bool = False
    barge_in_reply_ms: float = Field(default=420.0, gt=0.0, le=10000.0)


class InteractivePodcastUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    pause_offset_ms: Optional[int] = Field(default=None, ge=0, le=36000000)
    status_override: Optional[PodcastSessionStatus] = None


class InteractivePodcastRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    episode_id: str
    pause_offset_ms: int
    resume_cursor_ms: int
    listener_question: str
    aec_enabled: bool
    persist_voice_buffer: bool
    barge_in_reply_ms: float
    barge_in_sla_met: bool
    session_digest_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class InteractivePodcastListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[InteractivePodcastRunResponse]
    total: int
    degraded: bool = False


class BargeInRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    playback_offset_ms: int = Field(ge=0)
    user_utterance: str = Field(min_length=1)
    aec_confidence: float = Field(ge=0.0, le=1.0)
    aec_threshold: float = Field(default=0.75, ge=0.0, le=1.0)
    ephemeral_audio_bytes: Optional[str] = None
    prior_turns: list[str] = Field(default_factory=list)


class BargeInResponse(BaseModel):
    run_id: str
    tenant_id: str
    barge_in_accepted: bool
    playback_action: str
    resume_offset_ms: int
    voice_buffer_zeroized: bool
    context_window_turns: int
    response_turn_sha256: str
