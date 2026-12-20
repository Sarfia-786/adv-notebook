"""SurrealDB repository and external library migration engine for R41-F78."""

from __future__ import annotations

import json
import logging
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.library_migrator.library_migrator_schema import (
    FEATURE_ID,
    TABLE_NAME,
    LibraryImportItem,
)

logger = logging.getLogger(__name__)


def migrate_external_library_items(
    *,
    run_id: str,
    tenant_id: str,
    source_platform: str,
    items: list[LibraryImportItem],
) -> dict[str, Any]:
    """Import valid external library items while preserving unique tags.

    Corrupt items (``corrupt=True``) are routed to ``skipped_corrupt_ids`` with
    an R34 fallback skip log entry so the rest of the batch completes without aborting.
    """
    imported_ids: list[str] = []
    skipped_corrupt_ids: list[str] = []
    unique_tags: set[str] = set()

    for item in items:
        if item.corrupt:
            skipped_corrupt_ids.append(item.external_id)
            logger.warning(
                "R34 fallback skip: corrupt library item skipped "
                "(feature=%s run_id=%s tenant_id=%s platform=%s external_id=%s)",
                FEATURE_ID,
                run_id,
                tenant_id,
                source_platform,
                item.external_id,
            )
            continue

        imported_ids.append(item.external_id)
        for tag in item.tags:
            cleaned = tag.strip()
            if cleaned:
                unique_tags.add(cleaned)

    preserved_tags = sorted(unique_tags)
    canonical = json.dumps(
        {
            "source_platform": source_platform,
            "imported_ids": imported_ids,
            "skipped_corrupt_ids": skipped_corrupt_ids,
            "preserved_tags": preserved_tags,
        },
        sort_keys=True,
    )
    migration_sha256 = sha256_hex(canonical)
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "source_platform": source_platform,
        "imported_count": len(imported_ids),
        "skipped_corrupt_ids": skipped_corrupt_ids,
        "preserved_tags": preserved_tags,
        "migration_sha256": migration_sha256,
    }


class LibraryMigratorRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F78."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
