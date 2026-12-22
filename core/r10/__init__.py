"""R41-F05: R10 Local Audio/Meeting Ingestion core package."""

from __future__ import annotations

from core.r10.r10_local_audio_meeting_ingestion_adapter import (
    AudioIngestionRepository,
    evaluate_policy_dag,
    verify_audio_signature,
)
from core.r10.r10_local_audio_meeting_ingestion_schema import (
    CANONICAL_ROUTE,
    ENTITY_TABLE,
    EVENT_TYPE,
    FEATURE_ID,
    AudioIngestionCreateRequest,
    AudioIngestionListResponse,
    AudioIngestionRunResponse,
    AudioIngestionUpdateRequest,
    PolicyRuleNode,
)
from core.r10.r10_local_audio_meeting_ingestion_service import (
    AudioIngestionService,
    get_audio_ingestion_service,
)

__all__ = [
    "AudioIngestionCreateRequest",
    "AudioIngestionListResponse",
    "AudioIngestionRepository",
    "AudioIngestionRunResponse",
    "AudioIngestionService",
    "AudioIngestionUpdateRequest",
    "CANONICAL_ROUTE",
    "ENTITY_TABLE",
    "EVENT_TYPE",
    "FEATURE_ID",
    "PolicyRuleNode",
    "evaluate_policy_dag",
    "get_audio_ingestion_service",
    "verify_audio_signature",
]
