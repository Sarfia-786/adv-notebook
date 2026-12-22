"""Pydantic v2 schemas for R41-F52 (Cited Audio-to-Visual Slide Briefing Deck)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F52"
CONTRACT_VERSION = "r41-f52.v1"
EVENT_TYPE = "com.strataiq.r41.cited_audio_to_visual_slide_briefing_deck.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/cited-audio-to-visual-slide-briefing-deck"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f52-slide-briefing-deck"


class SlideCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., min_length=1, max_length=128)
    chunk_id: str = Field(..., min_length=1, max_length=128)
    page: Optional[int] = Field(default=None, ge=1)
    quote_excerpt: Optional[str] = Field(default=None, max_length=320)


class SlideFrameInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slide_index: int = Field(..., ge=1, le=100)
    headline: str = Field(..., min_length=2, max_length=160)
    bullets: list[str] = Field(..., min_length=1, max_length=8)
    audio_start_ms: int = Field(..., ge=0)
    audio_end_ms: int = Field(..., gt=0)
    source_citations: list[SlideCitation] = Field(..., min_length=1, max_length=12)


class CompiledSlideFrame(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slide_index: int
    headline: str
    bullets: list[str]
    word_count: int
    condensed: bool = False
    audio_start_ms: int
    audio_end_ms: int
    source_citations: list[SlideCitation]


class SlideBriefingDeckCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deck_title: str = Field(..., min_length=2, max_length=200)
    audio_episode_id: str = Field(..., min_length=1, max_length=128)
    export_format: Literal["pdf", "html", "json"] = "pdf"
    max_words_per_slide: int = Field(default=40, ge=10, le=60)
    strict_word_cap: bool = False
    auto_condense: bool = True
    slides: list[SlideFrameInput] = Field(..., min_length=1, max_length=40)


class SlideBriefingDeckUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    deck_title: Optional[str] = Field(default=None, min_length=2, max_length=200)
    export_format: Optional[Literal["pdf", "html", "json"]] = None
    slides: Optional[list[SlideFrameInput]] = Field(
        default=None, min_length=1, max_length=40
    )
    status_override: Optional[Literal["rendered", "reviewed", "published"]] = None


class SlideBriefingDeckRunResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    deck_title: str
    audio_episode_id: str
    export_format: str
    max_words_per_slide: int
    slide_count: int
    condensed_slide_count: int
    total_citation_count: int
    total_audio_duration_ms: int
    estimated_render_sec: float
    render_sla_met: bool
    export_sha256: str
    export_bytes_len: int
    slides: list[CompiledSlideFrame]
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class SlideBriefingDeckListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    items: list[SlideBriefingDeckRunResponse]
    total: int
    limit: int
    offset: int
    degraded: bool = False
