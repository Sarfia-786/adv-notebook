"""Pydantic v2 schemas and constants for R41-F03: Interactive Podcast Live Voice Q&A."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from core.prod_kernel import SCHEMA_VERSION

FEATURE_ID = "R41-F03"
ENTITY_TABLE = "adv_notebook_core_f03_state_f03"
EVENT_TYPE = "com.strataiq.r41.interactive_podcast_live_voice_q_a.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/interactive-podcast-live-voice-q-a"


class VoiceTurnDelta(BaseModel):
    """Single CRDT voice-turn delta submitted by a participant or host."""

    model_config = ConfigDict(extra="forbid")

    actor_id: str = Field(..., min_length=1, max_length=128)
    lamport_ts: int = Field(..., ge=0)
    vector_clock: dict[str, int] = Field(default_factory=dict)
    utterance: str = Field(..., min_length=1, max_length=2000)
    interrupt_ms: Optional[int] = Field(default=None, ge=0)


class VoiceQACreateRequest(BaseModel):
    """Request payload to initialize an interactive podcast live voice Q&A session."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["internal.core.v1"] = "internal.core.v1"
    podcast_episode_id: str = Field(..., min_length=1, max_length=128)
    locale: str = Field(default="en-US", min_length=2, max_length=32)
    initial_turns: list[VoiceTurnDelta] = Field(default_factory=list, max_length=128)
    compaction_threshold: int = Field(default=32, ge=2, le=512)
    metadata: dict[str, Any] = Field(default_factory=dict)


class VoiceQAUpdateRequest(BaseModel):
    """Optimistically locked delta update for an active voice Q&A session."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    delta_turns: list[VoiceTurnDelta] = Field(..., min_length=1, max_length=64)
    compact_snapshot: bool = False


class VoiceQARunResponse(BaseModel):
    """Serialized state snapshot of an interactive podcast live voice Q&A session."""

    schema_version: str = SCHEMA_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    podcast_episode_id: str
    locale: str
    lamport_clock: int
    vector_clock: dict[str, int]
    merged_turns: list[dict[str, Any]]
    compacted_turn_count: int
    snapshot_digest: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class VoiceQAListResponse(BaseModel):
    """Paginated listing of voice Q&A sessions for a tenant."""

    schema_version: str = SCHEMA_VERSION
    tenant_id: str
    items: list[VoiceQARunResponse]
    total: int
