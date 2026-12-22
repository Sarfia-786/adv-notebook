"""SurrealDB repository and semantic source-change diff engine for R41-F57."""

from __future__ import annotations

import difflib
import re
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.source_diff_alerts.source_diff_alerts_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)


def _tokenize(text: str) -> set[str]:
    return {tok.lower() for tok in _TOKEN_RE.findall(text)}


def evaluate_source_change_diff(
    *,
    run_id: str,
    tenant_id: str,
    baseline_text: str,
    updated_text: str,
    semantic_threshold: float = 0.15,
    brief_sections: list[str] | None = None,
) -> dict[str, Any]:
    """Compute SHA-256 snapshots, Jaccard semantic delta, unified diff, and impacted brief sections."""
    baseline_sha256 = sha256_hex(baseline_text)
    updated_sha256 = sha256_hex(updated_text)

    base_tokens = _tokenize(baseline_text)
    upd_tokens = _tokenize(updated_text)
    union = base_tokens | upd_tokens
    if not union:
        semantic_change_ratio = 0.0 if baseline_sha256 == updated_sha256 else 1.0
    else:
        jaccard_sim = len(base_tokens & upd_tokens) / len(union)
        semantic_change_ratio = round(1.0 - jaccard_sim, 4)

    diff_lines = list(
        difflib.unified_diff(
            baseline_text.splitlines(),
            updated_text.splitlines(),
            fromfile="baseline",
            tofile="updated",
            lineterm="",
        )
    )
    added_lines = sum(
        1 for line in diff_lines if line.startswith("+") and not line.startswith("+++")
    )
    removed_lines = sum(
        1 for line in diff_lines if line.startswith("-") and not line.startswith("---")
    )

    changed_tokens = base_tokens ^ upd_tokens
    impacted_sections: list[str] = []
    for section in brief_sections or []:
        sec_tokens = _tokenize(section)
        if sec_tokens & changed_tokens:
            impacted_sections.append(section)

    alert_triggered = semantic_change_ratio >= semantic_threshold
    resynthesis_required = alert_triggered
    unified_diff_preview = "\n".join(diff_lines[:40])
    diff_sha256 = sha256_hex(
        f"{baseline_sha256}:{updated_sha256}:{semantic_change_ratio}:{alert_triggered}"
    )

    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "baseline_sha256": baseline_sha256,
        "updated_sha256": updated_sha256,
        "semantic_change_ratio": semantic_change_ratio,
        "alert_triggered": alert_triggered,
        "resynthesis_required": resynthesis_required,
        "added_lines": added_lines,
        "removed_lines": removed_lines,
        "impacted_sections": impacted_sections,
        "unified_diff_preview": unified_diff_preview,
        "diff_sha256": diff_sha256,
    }


class SourceDiffAlertsRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F57."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
