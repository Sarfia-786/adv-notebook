"""R41-F55: R10 Meeting-Series & R21 Ticket-Cluster Auto-Ingest."""

from __future__ import annotations

from research.meeting_ticket_ingest.r10_meeting_series_r21_ticket_cluster_auto_ingest_adapter import (
    MeetingTicketIngestRepository,
    cluster_themes,
    filter_items_by_topic,
    process_ingest_items,
    scrub_item_pii,
)
from research.meeting_ticket_ingest.r10_meeting_series_r21_ticket_cluster_auto_ingest_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
    IngestBatchRequest,
    IngestSourceItem,
    MeetingTicketIngestCreateRequest,
    MeetingTicketIngestListResponse,
    MeetingTicketIngestRunResponse,
    MeetingTicketIngestUpdateRequest,
    PipelineStatus,
    SourceKind,
    ThemeCluster,
    TopicFilter,
)
from research.meeting_ticket_ingest.r10_meeting_series_r21_ticket_cluster_auto_ingest_service import (
    MeetingTicketIngestService,
    get_meeting_ticket_ingest_service,
    reset_meeting_ticket_ingest_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "IngestBatchRequest",
    "IngestSourceItem",
    "MeetingTicketIngestCreateRequest",
    "MeetingTicketIngestListResponse",
    "MeetingTicketIngestRepository",
    "MeetingTicketIngestRunResponse",
    "MeetingTicketIngestService",
    "MeetingTicketIngestUpdateRequest",
    "PipelineStatus",
    "SourceKind",
    "TABLE_NAME",
    "ThemeCluster",
    "TopicFilter",
    "cluster_themes",
    "filter_items_by_topic",
    "get_meeting_ticket_ingest_service",
    "process_ingest_items",
    "reset_meeting_ticket_ingest_service",
    "scrub_item_pii",
]
