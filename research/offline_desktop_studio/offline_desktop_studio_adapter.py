"""SurrealDB repository and LWW-Element-Set CRDT sync engine for R41-F77."""

from __future__ import annotations

import json
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.offline_desktop_studio.offline_desktop_studio_schema import (
    FEATURE_ID,
    TABLE_NAME,
    CrdtDeltaOp,
)


def reconcile_crdt_delta_sync(
    *,
    run_id: str,
    tenant_id: str,
    local_ops: list[CrdtDeltaOp],
    remote_ops: list[CrdtDeltaOp],
    vault_boot_ms: float,
) -> dict[str, Any]:
    """Perform deterministic LWW-Element-Set CRDT merge keyed by doc_id.

    Ties are broken lexicographically by (lamport_ts, node_id).
    """
    winners: dict[str, CrdtDeltaOp] = {}
    conflicts_resolved = 0

    for op in [*local_ops, *remote_ops]:
        current = winners.get(op.doc_id)
        if current is None:
            winners[op.doc_id] = op
            continue
        if current.content_sha256 != op.content_sha256:
            conflicts_resolved += 1
        if (op.lamport_ts, op.node_id) > (current.lamport_ts, current.node_id):
            winners[op.doc_id] = op

    merged_doc_states = {
        doc_id: winners[doc_id].content_sha256 for doc_id in sorted(winners)
    }
    boot_sla_met = vault_boot_ms < 500.0
    sync_sha256 = sha256_hex(
        json.dumps(
            {
                "merged_doc_states": merged_doc_states,
                "conflicts_resolved": conflicts_resolved,
                "boot_sla_met": boot_sla_met,
            },
            sort_keys=True,
        )
    )
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "merged_doc_states": merged_doc_states,
        "conflicts_resolved": conflicts_resolved,
        "boot_sla_met": boot_sla_met,
        "vault_boot_ms": vault_boot_ms,
        "sync_sha256": sync_sha256,
    }


class OfflineDesktopStudioRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F77."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
