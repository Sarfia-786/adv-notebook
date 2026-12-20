"""SurrealDB repository and dispatch evaluation engine for R41-F74."""

from __future__ import annotations

import json
from typing import Any, Optional

from core.prod_kernel import SurrealStateRepository, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.scheduled_briefings.scheduled_briefings_schema import (
    FEATURE_ID,
    TABLE_NAME,
)


def evaluate_scheduled_briefing_dispatch(
    *,
    run_id: str,
    tenant_id: str,
    cron_expr: str,
    previous_source_hashes: list[str],
    current_source_hashes: list[str],
    estimated_cost_usd: float,
    max_budget_usd: float,
) -> dict[str, Any]:
    """Validate 5-field cron syntax and evaluate delta/budget gating for dispatch."""
    normalized_cron = " ".join(cron_expr.split())
    if len(normalized_cron.split()) != 5:
        raise InvalidInputError(
            f"Invalid cron expression '{cron_expr}': expected exactly 5 fields."
        )

    diff_hashes = sorted(set(previous_source_hashes) ^ set(current_source_hashes))
    changed_sources_count = len(diff_hashes)
    budget_approved = estimated_cost_usd <= max_budget_usd
    should_dispatch = changed_sources_count > 0 and budget_approved

    skip_reason: Optional[str] = None
    if not should_dispatch:
        if changed_sources_count == 0 and not budget_approved:
            skip_reason = "no_source_changes_and_budget_exceeded"
        elif changed_sources_count == 0:
            skip_reason = "no_source_changes"
        else:
            skip_reason = "budget_exceeded"

    digest_payload = {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "cron_expr": normalized_cron,
        "diff_hashes": diff_hashes,
        "changed_sources_count": changed_sources_count,
        "estimated_cost_usd": estimated_cost_usd,
        "max_budget_usd": max_budget_usd,
        "budget_approved": budget_approved,
        "should_dispatch": should_dispatch,
        "skip_reason": skip_reason,
    }
    dispatch_sha256 = sha256_hex(json.dumps(digest_payload, sort_keys=True))
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "cron_expr": normalized_cron,
        "changed_sources_count": changed_sources_count,
        "budget_approved": budget_approved,
        "should_dispatch": should_dispatch,
        "skip_reason": skip_reason,
        "dispatch_sha256": dispatch_sha256,
    }


class ScheduledBriefingsRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F74."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
