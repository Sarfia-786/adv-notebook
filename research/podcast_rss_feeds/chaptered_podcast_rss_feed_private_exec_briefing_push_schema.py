"""Pydantic v2 schemas for R41-F53 (Chaptered Podcast RSS Feed & Private Exec Briefing Push)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F53"
CONTRACT_VERSION = "r41-f53.v1"
EVENT_TYPE = "com.strataiq.r41.chaptered_podcast_rss_feed_private_exec_briefing_push.v1"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/chaptered-podcast-rss-feed-private-exec-briefing-push"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f53-podcast-rss-feeds"


class PodcastChapter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=2, max_length=140)
    start_ms: int = Field(..., ge=0)
    citation_url: Optional[str] = Field(default=None, max_length=512)


class PodcastRssEpisode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    episode_id: str = Field(..., min_length=1, max_length=128)
    title: str = Field(..., min_length=2, max_length=200)
    summary: str = Field(..., min_length=2, max_length=1000)
    enclosure_url: str = Field(..., min_length=8, max_length=1024)
    enclosure_bytes: int = Field(..., ge=1024)
    duration_ms: int = Field(..., ge=1000)
    chapters: list[PodcastChapter] = Field(..., min_length=1, max_length=50)


class PodcastRssFeedCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feed_title: str = Field(..., min_length=2, max_length=180)
    subscriber_id: str = Field(..., min_length=2, max_length=128)
    delivery_channel: Literal[
        "apple_podcasts", "spotify_private", "pocket_casts", "exec_push"
    ] = "apple_podcasts"
    token_ttl_days: int = Field(default=30, ge=1, le=365)
    episodes: list[PodcastRssEpisode] = Field(..., min_length=1, max_length=50)


class PodcastRssFeedUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    feed_title: Optional[str] = Field(default=None, min_length=2, max_length=180)
    episodes: Optional[list[PodcastRssEpisode]] = Field(
        default=None, min_length=1, max_length=50
    )
    weekly_listen_rate_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    status_override: Optional[Literal["active", "paused", "revoked"]] = None


class PodcastRssRevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    reason: str = Field(default="manual_rotation", min_length=2, max_length=120)


class PodcastRssFeedRunResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    feed_title: str
    subscriber_id: str
    delivery_channel: str
    token_epoch: int
    token_expires_at: str
    private_feed_token: str
    private_feed_path: str
    episode_count: int
    total_chapter_count: int
    feed_xml_sha256: str
    weekly_listen_rate_pct: float
    listen_target_met: bool
    episodes: list[PodcastRssEpisode]
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class PodcastRssFeedListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    items: list[PodcastRssFeedRunResponse]
    total: int
    limit: int
    offset: int
    degraded: bool = False
