"""SurrealDB repository and FSRS scheduling adapter for R41-F60."""

from __future__ import annotations

from typing import Any, Optional

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.fsrs_flashcards.fsrs_flashcards_schema import FEATURE_ID, TABLE_NAME

DIFFICULTY_MIN = 1.0
DIFFICULTY_MAX = 10.0
STABILITY_FLOOR = 0.4
ESCALATION_DIFFICULTY_THRESHOLD = 8.5


def schedule_fsrs_review(
    *,
    run_id: str,
    tenant_id: str,
    card_id: str,
    rating: int,
    elapsed_days: float,
    stability: float,
    difficulty: float,
    lapses: int,
    lapse_threshold: int = 3,
    desired_retention: float = 0.9,
) -> dict[str, Any]:
    """Compute next FSRS memory state, review interval, and R42 DeepTutor escalation.

    Ratings: 1=Again, 2=Hard, 3=Good, 4=Easy.
    """
    if rating not in (1, 2, 3, 4):
        raise InvalidInputError(f"Invalid FSRS rating {rating!r}; expected 1..4.")
    if elapsed_days < 0.0:
        raise InvalidInputError("elapsed_days must be >= 0.0.")
    if stability <= 0.0:
        raise InvalidInputError("stability must be > 0.0.")
    if not (DIFFICULTY_MIN <= difficulty <= DIFFICULTY_MAX):
        raise InvalidInputError("difficulty must be in [1.0, 10.0].")
    if lapses < 0:
        raise InvalidInputError("lapses must be >= 0.")
    if lapse_threshold < 1:
        raise InvalidInputError("lapse_threshold must be >= 1.")
    if not (0.5 < desired_retention < 1.0):
        raise InvalidInputError(
            "desired_retention must be strictly between 0.5 and 1.0."
        )

    # Exact FSRS retrievability curve: R = (1 + t / (9 * S))^-1
    retrievability = (1.0 + elapsed_days / (9.0 * stability)) ** -1.0

    # Difficulty update clamped to [1.0, 10.0]
    raw_difficulty = difficulty - 0.8 * (rating - 3)
    new_difficulty = min(DIFFICULTY_MAX, max(DIFFICULTY_MIN, raw_difficulty))

    # Lapse counter increment on Again (1)
    new_lapses = lapses + (1 if rating == 1 else 0)

    # Stability update per rating
    if rating == 1:
        new_stability = max(STABILITY_FLOOR, stability * 0.4)
    elif rating == 2:
        new_stability = stability * 1.2
    elif rating == 3:
        new_stability = stability * (
            1.0 + (11.0 - new_difficulty) * 0.15 * (1.0 - retrievability + 0.5)
        )
    else:  # rating == 4 (Easy)
        new_stability = stability * (
            1.0 + (11.0 - new_difficulty) * 0.25 * (1.0 - retrievability + 0.6)
        )

    # Optimal interval targeting desired_retention
    next_interval_days = max(
        1, round(9.0 * new_stability * (1.0 / desired_retention - 1.0))
    )

    # R42 DeepTutor escalation evaluation
    reasons: list[str] = []
    if new_lapses >= lapse_threshold:
        reasons.append(f"lapse_threshold_reached ({new_lapses} >= {lapse_threshold})")
    if new_difficulty >= ESCALATION_DIFFICULTY_THRESHOLD:
        reasons.append(
            f"high_difficulty ({round(new_difficulty, 4)} >= {ESCALATION_DIFFICULTY_THRESHOLD})"
        )
    escalate_to_deeptutor = bool(reasons)
    deeptutor_handoff_reason: Optional[str] = "; ".join(reasons) if reasons else None

    result: dict[str, Any] = {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "card_id": card_id,
        "rating": rating,
        "elapsed_days": elapsed_days,
        "retrievability": round(retrievability, 6),
        "previous_stability": stability,
        "new_stability": round(new_stability, 6),
        "previous_difficulty": difficulty,
        "new_difficulty": round(new_difficulty, 6),
        "previous_lapses": lapses,
        "new_lapses": new_lapses,
        "lapse_threshold": lapse_threshold,
        "desired_retention": desired_retention,
        "next_interval_days": next_interval_days,
        "escalate_to_deeptutor": escalate_to_deeptutor,
        "deeptutor_handoff_reason": deeptutor_handoff_reason,
    }
    result["schedule_sha256"] = sha256_hex(canonical_json(result))
    return result


class FsrsFlashcardRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F60 spaced-repetition flashcard decks."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
