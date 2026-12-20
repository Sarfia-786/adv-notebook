"""R41-F60: Spaced-Repetition Flashcards & R42 DeepTutor Escalation."""

from research.fsrs_flashcards.fsrs_flashcards_adapter import (
    FsrsFlashcardRepository,
    schedule_fsrs_review,
)
from research.fsrs_flashcards.fsrs_flashcards_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
    FlashcardCreateRequest,
    FlashcardListResponse,
    FlashcardRunResponse,
    FlashcardUpdateRequest,
    FsrsReviewRequest,
    FsrsReviewResponse,
)
from research.fsrs_flashcards.fsrs_flashcards_service import (
    FsrsFlashcardsService,
    get_fsrs_flashcards_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "TABLE_NAME",
    "FlashcardCreateRequest",
    "FlashcardListResponse",
    "FlashcardRunResponse",
    "FlashcardUpdateRequest",
    "FsrsFlashcardRepository",
    "FsrsFlashcardsService",
    "FsrsReviewRequest",
    "FsrsReviewResponse",
    "get_fsrs_flashcards_service",
    "schedule_fsrs_review",
]
