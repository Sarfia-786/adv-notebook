"""Pydantic v2 schemas for R41-F55 (R10 Meeting-Series & R21 Ticket-Cluster Auto-Ingest)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F55"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_meeting_ticket_ingest_f55"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/r10-meeting-series-r21-ticket-cluster-auto-ingest"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f55-meeting-ticket-ingest"
EVENT_TYPE = "com.strataiq.r41.r10_meeting_series_r21_ticket_cluster_auto_ingest.v1"

SourceKind = Literal["r10_meeting", "r21_ticket"]
PipelineStatus = Literal["active", "paused", "completed", "archived"]


class IngestSourceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(min_length=1, max_length=128)
    source_kind: SourceKind
    title: str = Field(min_length=1, max_length=300)
    body_text: str = Field(min_length=1, max_length=20000)
    tags: list[str] = Field(default_factory=list, max_length=50)
    speaker_or_customer: str | None = Field(default=None, max_length=200)


class TopicFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    include_topics: list[str] = Field(default_factory=list, max_length=100)
    exclude_topics: list[str] = Field(default_factory=list, max_length=100)
    min_word_count: int = Field(default=3, ge=1, le=5000)


class ThemeCluster(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: str = Field(min_length=1, max_length=128)
    item_count: int = Field(ge=1)
    item_ids: list[str] = Field(default_factory=list)
    sample_excerpt: str = ""


class MeetingTicketIngestCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pipeline_name: str = Field(min_length=2, max_length=160)
    items: list[IngestSourceItem] = Field(default_factory=list, max_length=500)
    topic_filter: TopicFilter = Field(default_factory=TopicFilter)
    pii_scrub_enabled: bool = True


class MeetingTicketIngestUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    pipeline_name: str | None = Field(default=None, min_length=2, max_length=160)
    topic_filter: TopicFilter | None = None
    pii_scrub_enabled: bool | None = None
    status_override: PipelineStatus | None = None


class IngestBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    items: list[IngestSourceItem] = Field(min_length=1, max_length=500)


class MeetingTicketIngestRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    pipeline_name: str
    topic_filter: TopicFilter
    pii_scrub_enabled: bool
    items: list[IngestSourceItem]
    ingested_count: int
    filtered_out_count: int
    tagged_ingest_rate_pct: float
    pii_redactions_count: int
    pii_categories_found: list[str]
    theme_clusters: list[ThemeCluster]
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class MeetingTicketIngestListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[MeetingTicketIngestRunResponse]
    total: int
    degraded: bool = False
