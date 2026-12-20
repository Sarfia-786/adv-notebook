"""Versioned Pydantic v2 schemas for R41-F02 (R02 646-Lang Multi-Speaker Podcasts)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from core.prod_kernel import SCHEMA_VERSION

FEATURE_ID = "R41-F02"
ENTITY_TABLE = "adv_notebook_core_f02_state_f02"
EVENT_TYPE = "com.strataiq.r41.r02_646_lang_multi_speaker_podcasts.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r02-646-lang-multi-speaker-podcasts"
ALIAS_ROUTE = "/api/v2/adv_notebook/podcasts-v2"

SUPPORTED_LANGUAGE_COUNT = 646


class SpeakerProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker_id: str = Field(..., min_length=1, max_length=64)
    voice_name: str = Field(..., min_length=1, max_length=128)
    bcp47_lang: str = Field(..., min_length=2, max_length=35)
    role: Literal["host", "guest", "narrator", "moderator"] = "host"
    speaking_rate: float = Field(default=1.0, ge=0.5, le=2.0)


class PodcastV2CreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["internal.core.v1"] = SCHEMA_VERSION  # type: ignore[assignment]
    episode_title: str = Field(..., min_length=1, max_length=256)
    source_ids: list[str] = Field(..., min_length=1, max_length=32)
    target_language: str = Field(..., min_length=2, max_length=35)
    speakers: list[SpeakerProfileInput] = Field(..., min_length=1, max_length=8)
    chunk_size_bytes: int = Field(default=65536, ge=4096, le=1048576)
    max_worker_concurrency: int = Field(default=4, ge=1, le=32)
    metadata: dict[str, Any] = Field(default_factory=dict)


class PodcastV2UpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    target_language: Optional[str] = Field(default=None, min_length=2, max_length=35)
    max_worker_concurrency: Optional[int] = Field(default=None, ge=1, le=32)
    status_override: Optional[Literal["completed", "paused", "archived"]] = None


class PodcastV2RunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    episode_title: str
    source_ids: list[str]
    target_language: str
    speaker_count: int
    stream_chunk_count: int
    adaptive_worker_cap: int
    deterministic_cache_key: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class PodcastV2ListResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    tenant_id: str
    items: list[PodcastV2RunResponse]
    total: int


class PodcastCompileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    script_turns: list[dict[str, str]] = Field(..., min_length=1, max_length=500)
    speaking_rate: float = Field(default=1.0, ge=0.5, le=2.0)


class PodcastCompileResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    run_id: str
    tenant_id: str
    compiled_ssml: str
    turn_count: int
    total_words: int
    estimated_duration_seconds: float
    audio_cache_sha256: str
    languages_detected: list[str]
