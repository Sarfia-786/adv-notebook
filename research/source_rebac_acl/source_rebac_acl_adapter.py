"""SurrealDB repository and fail-closed ReBAC source ACL filter engine for R41-F64."""

from __future__ import annotations

import json
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.source_rebac_acl.source_rebac_acl_schema import (
    FEATURE_ID,
    TABLE_NAME,
    SourceAclChunk,
)

ROLE_HIERARCHY: dict[str, int] = {
    "none": 0,
    "viewer": 1,
    "editor": 2,
    "admin": 3,
    "owner": 4,
}
_DENY_ALL_REQUIRED_RANK = ROLE_HIERARCHY["owner"] + 1


def _normalize_role(role: str) -> str:
    """Normalize role string; unrecognized roles fail closed to 'none'."""
    cleaned = role.strip().lower()
    return cleaned if cleaned in ROLE_HIERARCHY else "none"


def filter_sources_by_rebac(
    *,
    run_id: str,
    tenant_id: str,
    caller_role: str,
    caller_source_roles: dict[str, str],
    chunks: list[SourceAclChunk],
) -> dict[str, Any]:
    """Filter source chunks using strict ReBAC role hierarchy with zero text leakage.

    Role hierarchy: owner > admin > editor > viewer > none.
    Per-source override in caller_source_roles[source_id] takes precedence over
    caller_role (including explicit downgrades to 'none').
    """
    base_role = _normalize_role(caller_role)
    allowed_chunks: list[dict[str, Any]] = []
    redacted_placeholders: list[dict[str, Any]] = []
    allowed_source_set: set[str] = set()
    denied_source_set: set[str] = set()
    redacted_count = 0

    for chunk in chunks:
        raw_override = (
            caller_source_roles[chunk.source_id]
            if chunk.source_id in caller_source_roles
            else base_role
        )
        effective_role = _normalize_role(raw_override)
        effective_rank = ROLE_HIERARCHY[effective_role]

        req_cleaned = chunk.required_role.strip().lower()
        required_rank = ROLE_HIERARCHY.get(req_cleaned, _DENY_ALL_REQUIRED_RANK)
        required_role = req_cleaned if req_cleaned in ROLE_HIERARCHY else "owner+"

        if effective_rank >= required_rank:
            allowed_source_set.add(chunk.source_id)
            allowed_chunks.append(
                {
                    "source_id": chunk.source_id,
                    "chunk_id": chunk.chunk_id,
                    "text": chunk.text,
                    "required_role": required_role,
                    "effective_role": effective_role,
                    "redacted": False,
                }
            )
        else:
            denied_source_set.add(chunk.source_id)
            if chunk.redact_if_denied:
                redacted_count += 1
                redacted_placeholders.append(
                    {
                        "source_id": chunk.source_id,
                        "chunk_id": chunk.chunk_id,
                        "text": f"[REDACTED_ACL:{chunk.source_id}]",
                        "required_role": required_role,
                        "effective_role": effective_role,
                        "redacted": True,
                    }
                )

    allowed_source_ids = sorted(allowed_source_set)
    denied_source_ids = sorted(denied_source_set)

    # Audit digest excludes denied plaintext to guarantee zero leakage.
    decision_material = {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "caller_role": base_role,
        "allowed_source_ids": allowed_source_ids,
        "denied_source_ids": denied_source_ids,
        "allowed_chunk_ids": [c["chunk_id"] for c in allowed_chunks],
        "redacted_chunk_ids": [c["chunk_id"] for c in redacted_placeholders],
        "redacted_count": redacted_count,
    }
    decision_sha256 = sha256_hex(json.dumps(decision_material, sort_keys=True))

    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "caller_role": base_role,
        "allowed_chunks": allowed_chunks,
        "redacted_placeholders": redacted_placeholders,
        "allowed_source_ids": allowed_source_ids,
        "denied_source_ids": denied_source_ids,
        "redacted_count": redacted_count,
        "decision_sha256": decision_sha256,
    }


class SourceRebacAclRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F64."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
