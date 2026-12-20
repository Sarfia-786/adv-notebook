"""Pydantic v2 schemas for R41-F60 (Spaced-Repetition Flashcards & R42 DeepTutor Escalation)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F60"
TABLE_NAME = "adv_notebook_fsrs_flashcards_f60"
CONTRACT_VERSION = "r41-f60.v1"
EVENT_TYPE = "com.strataiq.r41.fsrs_flashcards_r42_deeptutor_escalation.v1"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/spaced-repetition-flashcards-r42-deeptutor-escalation"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f60"


class FlashcardCreateRequest(BaseModel):
    """Request payload to create a new spaced-repetition flashcard deck."""

    model_config = ConfigDict(extra="forbid")

    deck_title: str = Field(..., min_length=2, max_length=180)
    subject_id: str = Field(default="default", min_length=1, max_length=128)
    card_count: int = Field(default=1, ge=1, le=5000)
    desired_retention: float = Field(default=0.9, gt=0.5, lt=1.0)
    lapse_threshold: int = Field(default=3, ge=1, le=50)
    tags: list[str] = Field(default_factory=list, max_length=50)
    metadata: dict[str, Any] = Field(default_factory=dict)


class FlashcardUpdateRequest(BaseModel):
    """Request payload to update an existing flashcard deck with optimistic locking."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    deck_title: Optional[str] = Field(default=None, min_length=2, max_length=180)
    card_count: Optional[int] = Field(default=None, ge=1, le=5000)
    desired_retention: Optional[float] = Field(default=None, gt=0.5, lt=1.0)
    lapse_threshold: Optional[int] = Field(default=None, ge=1, le=50)
    tags: Optional[list[str]] = Field(default=None, max_length=50)
    status_override: Optional[Literal["active", "paused", "archived", "escalated"]] = (
        None
    )


class FsrsReviewRequest(BaseModel):
    """Request payload to submit a single FSRS flashcard review."""

    model_config = ConfigDict(extra="forbid")

    card_id: str = Field(..., min_length=1, max_length=128)
    rating: int = Field(..., ge=1, le=4, description="1=Again, 2=Hard, 3=Good, 4=Easy")
    elapsed_days: float = Field(default=1.0, ge=0.0)
    stability: float = Field(default=2.5, gt=0.0)
    difficulty: float = Field(default=5.0, ge=1.0, le=10.0)
    lapses: int = Field(default=0, ge=0)
    lapse_threshold: int = Field(default=3, ge=1)
    desired_retention: float = Field(default=0.9, gt=0.5, lt=1.0)


class FsrsReviewResponse(BaseModel):
    """Response payload with updated FSRS scheduling metrics and R42 escalation signal."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    run_id: str
    tenant_id: str
    card_id: str
    rating: int
    elapsed_days: float
    retrievability: float
    previous_stability: float
    new_stability: float
    previous_difficulty: float
    new_difficulty: float
    previous_lapses: int
    new_lapses: int
    lapse_threshold: int
    desired_retention: float
    next_interval_days: int
    escalate_to_deeptutor: bool
    deeptutor_handoff_reason: Optional[str] = None
    schedule_sha256: str
    latency_ms: float = 0.0


class FlashcardRunResponse(BaseModel):
    """Response payload representing a persisted flashcard deck record."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    deck_title: str
    subject_id: str
    card_count: int
    desired_retention: float
    lapse_threshold: int
    review_count: int
    escalated_card_count: int
    tags: list[str]
    metadata: dict[str, Any] = Field(default_factory=dict)
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class FlashcardListResponse(BaseModel):
    """Paginated list response for flashcard decks."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CONTRACT_VERSION
    items: list[FlashcardRunResponse]
    total: int
    limit: int
    offset: int
    degraded: bool = False
