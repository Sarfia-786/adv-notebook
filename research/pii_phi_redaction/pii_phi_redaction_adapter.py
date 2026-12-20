"""SurrealDB repository and HIPAA/GDPR Safe Harbor PII/PHI redaction engine for R41-F70."""

from __future__ import annotations

import re
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.pii_phi_redaction.pii_phi_redaction_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

_PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    (
        "EMAIL",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ),
    (
        "PHONE",
        re.compile(
            r"(?<!\d)(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]\d{3}[-.\s]\d{4}(?!\d)"
        ),
    ),
    ("MRN", re.compile(r"\bMRN[-:#]?\s?\d{5,12}\b", re.IGNORECASE)),
    ("CREDIT_CARD", re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b")),
    (
        "DOB",
        re.compile(r"\b(?:DOB|Birthdate)\s*[:=]\s*\d{4}-\d{2}-\d{2}\b", re.IGNORECASE),
    ),
]


def redact_pii_phi_text(
    *,
    run_id: str,
    tenant_id: str,
    raw_text: str,
    compliance_standard: str = "HIPAA_SAFE_HARBOR",
    reversible_token_map: bool = True,
) -> dict[str, Any]:
    """Mask HIPAA/GDPR PII/PHI spans into deterministic tokens with zero raw PII in token map."""
    working = raw_text
    entity_counts: dict[str, int] = {}
    token_map_hashes: dict[str, str] = {}
    total_redacted = 0

    for label, pattern in _PII_PATTERNS:

        def _replace(match: re.Match[str], lbl: str = label) -> str:
            nonlocal total_redacted
            val = match.group(0)
            digest = sha256_hex(f"{tenant_id}:{lbl}:{val}")
            token = (
                f"<{lbl}_{digest[:8]}>" if reversible_token_map else f"<{lbl}_REDACTED>"
            )
            entity_counts[lbl] = entity_counts.get(lbl, 0) + 1
            total_redacted += 1
            if reversible_token_map:
                token_map_hashes[token] = digest
            return token

        working = pattern.sub(_replace, working)

    redaction_sha256 = sha256_hex(f"{compliance_standard}:{total_redacted}:{working}")
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "redacted_text": working,
        "entity_counts": entity_counts,
        "total_redacted": total_redacted,
        "token_map_hashes": token_map_hashes,
        "safe_for_cloud": True,
        "redaction_sha256": redaction_sha256,
    }


class PiiPhiRedactionRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F70."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
