"""Pydantic v2 schemas for R41-F46 (Video/Audio Source Timestamp Citations)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F46"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_media_timestamps_f46"
CANONICAL_ROUTE = "/api/v2/adv_notebook/video-audio-source-timestamp-citations"
ALIAS_ROUTE = "/api/v2/adv_notebook/media-timestamps"
EVENT_TYPE = "com.strataiq.r41.video_audio_source_timestamp_citations.v1"

TimestampStatus = Literal["indexed", "verified", "archived"]


class MediaTimestampCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    media_id: str = Field(min_length=2, max_length=120)
    media_duration_ms: int = Field(ge=100, le=86400000)
    quote_text: str = Field(min_length=3, max_length=2000)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=1)
    seek_latency_ms: float = Field(default=145.0, gt=0.0, le=10000.0)


class MediaTimestampUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    start_ms: Optional[int] = Field(default=None, ge=0)
    end_ms: Optional[int] = Field(default=None, ge=1)
    status_override: Optional[TimestampStatus] = None


class MediaTimestampRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    media_id: str
    media_duration_ms: int
    quote_text: str
    start_ms: int
    end_ms: int
    seek_latency_ms: float
    seek_sla_met: bool
    signed_proxy_token: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class MediaTimestampListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[MediaTimestampRunResponse]
    total: int
    degraded: bool = False
