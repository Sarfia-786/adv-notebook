"""SurrealDB repository and cryptographic WORM SHA-256 hash-chain verifier for R41-F72."""

from __future__ import annotations

import hmac
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.provenance_audit_ledger.provenance_audit_ledger_schema import (
    FEATURE_ID,
    TABLE_NAME,
    ProvenanceLedgerEntry,
)


def compute_provenance_entry_hash(entry: ProvenanceLedgerEntry) -> str:
    """Compute canonical SHA-256 WORM ledger hash linking prev_hash, sources, model, prompt, and output."""
    sources_str = ",".join(sorted(entry.source_hashes))
    material = (
        f"{entry.entry_id}|{entry.prev_hash}|{sources_str}|"
        f"{entry.model_id}|{entry.prompt_sha256}|{entry.output_sha256}"
    )
    return sha256_hex(material)


def verify_provenance_hash_chain(
    *,
    run_id: str,
    tenant_id: str,
    entries: list[ProvenanceLedgerEntry],
) -> dict[str, Any]:
    """Verify WORM hash-chain continuity and detect any tampered entry or broken prev_hash link."""
    tampered_entry_ids: list[str] = []
    verified_count = 0
    expected_prev: str | None = None
    head_hash = "GENESIS"

    for idx, entry in enumerate(entries):
        computed = compute_provenance_entry_hash(entry)
        link_ok = (
            True
            if idx == 0
            else hmac.compare_digest(entry.prev_hash, expected_prev or "")
        )
        claim_ok = (
            True
            if not entry.claimed_entry_hash
            else hmac.compare_digest(entry.claimed_entry_hash, computed)
        )
        if link_ok and claim_ok:
            verified_count += 1
        else:
            tampered_entry_ids.append(entry.entry_id)
        expected_prev = computed
        head_hash = computed

    chain_valid = len(tampered_entry_ids) == 0
    receipt_sha256 = sha256_hex(
        f"{run_id}:{tenant_id}:{chain_valid}:{verified_count}:{head_hash}"
    )
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "chain_valid": chain_valid,
        "verified_count": verified_count,
        "tampered_entry_ids": tampered_entry_ids,
        "head_hash": head_hash,
        "receipt_sha256": receipt_sha256,
    }


class ProvenanceAuditLedgerRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F72."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
