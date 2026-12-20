"""SurrealDB repository and pyramid-principle memo builder for R41-F62."""

from __future__ import annotations

import difflib
from typing import Any, Optional

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.executive_memo.executive_memo_schema import FEATURE_ID, TABLE_NAME


def build_executive_policy_memo(
    *,
    run_id: str,
    tenant_id: str,
    title: str,
    executive_summary: str,
    key_recommendations: list[str],
    source_ids: list[str],
    word_cap: int = 500,
    watermark_text: str = "DRAFT - CONFIDENTIAL",
    previous_draft: Optional[str] = None,
) -> dict[str, Any]:
    """Compose a pyramid-principle 1-page memo with word cap, citation density, and redline diff."""
    recs_md = "\n".join(
        f"- {rec.strip()}" for rec in key_recommendations if rec.strip()
    )
    cites_md = " ".join(f"[{sid}]" for sid in source_ids)
    raw_md = (
        f"<!-- WATERMARK: {watermark_text} -->\n"
        f"# {title}\n\n"
        f"## Bottom Line Up Front\n{executive_summary.strip()}\n\n"
        f"## Recommendations\n{recs_md}\n\n"
        f"## Sources\n{cites_md}\n"
    )
    words = raw_md.split()
    capped = len(words) > word_cap
    if capped:
        raw_md = " ".join(words[:word_cap]) + " ..."
        word_count = word_cap
    else:
        word_count = len(words)

    citation_density = round(len(source_ids) / max(1, word_count), 4)
    redline_diff = ""
    if previous_draft is not None:
        redline_diff = "\n".join(
            difflib.unified_diff(
                previous_draft.splitlines(),
                raw_md.splitlines(),
                fromfile="previous",
                tofile="current",
                lineterm="",
            )
        )

    memo_sha256 = sha256_hex(f"{raw_md}\n{watermark_text}\n{cites_md}")
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "pyramid_markdown": raw_md,
        "word_count": word_count,
        "citation_density": citation_density,
        "capped": capped,
        "redline_diff": redline_diff,
        "memo_sha256": memo_sha256,
    }


class ExecutiveMemoRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F62."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
