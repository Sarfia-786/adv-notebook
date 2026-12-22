"""R11 CRDT Multiplayer Research Notes (`R41-F06`) core package."""

from core.r11.r11_crdt_multiplayer_research_notes_adapter import CrdtNotesRepository
from core.r11.r11_crdt_multiplayer_research_notes_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    ENTITY_TABLE,
    EVENT_TYPE,
    FEATURE_ID,
    CrdtNotesCreateRequest,
    CrdtNotesListResponse,
    CrdtNotesRunResponse,
    CrdtNotesUpdateRequest,
)
from core.r11.r11_crdt_multiplayer_research_notes_service import (
    CrdtNotesService,
    get_crdt_notes_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CrdtNotesCreateRequest",
    "CrdtNotesListResponse",
    "CrdtNotesRepository",
    "CrdtNotesRunResponse",
    "CrdtNotesService",
    "CrdtNotesUpdateRequest",
    "ENTITY_TABLE",
    "EVENT_TYPE",
    "FEATURE_ID",
    "get_crdt_notes_service",
]
