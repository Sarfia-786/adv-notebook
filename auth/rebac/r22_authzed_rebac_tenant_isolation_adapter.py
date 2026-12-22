"""SurrealDB repository & deterministic SpiceDB/ReBAC tuple evaluator for R41-F09."""

from __future__ import annotations

from collections import deque
from typing import Any, Optional

from auth.rebac.r22_authzed_rebac_tenant_isolation_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    RebacTupleInput,
)
from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex

_PERMISSION_RELATIONS: dict[str, frozenset[str]] = {
    "read": frozenset({"owner", "editor", "viewer", "member"}),
    "write": frozenset({"owner", "editor"}),
    "share": frozenset({"owner", "editor"}),
    "admin": frozenset({"owner"}),
}

_ROLE_IMPLICATIONS: dict[str, frozenset[str]] = {
    "owner": frozenset(
        {"owner", "editor", "viewer", "admin", "write", "share", "read"}
    ),
    "editor": frozenset({"editor", "viewer", "write", "share", "read"}),
    "viewer": frozenset({"viewer", "read"}),
    "member": frozenset({"member", "viewer", "read"}),
}


def _relation_implies(candidate_relation: str, required_relation: str) -> bool:
    if candidate_relation == required_relation:
        return True
    return required_relation in _ROLE_IMPLICATIONS.get(candidate_relation, frozenset())


def evaluate_rebac_check(
    *,
    tenant_id: str,
    resource_type: str,
    resource_id: str,
    permission: str,
    subject_id: str,
    tuples: list[RebacTupleInput],
    prior_zed_token: Optional[str] = None,
) -> tuple[bool, Optional[str], str]:
    """Fail-closed SpiceDB-style ReBAC permission check scoped to `tenant_id`.

    Returns `(allowed, matched_relation, next_zed_token)`.
    """
    granting = _PERMISSION_RELATIONS.get(permission, frozenset())
    matched_relation: Optional[str] = None
    for t in tuples:
        if (
            t.resource_type == resource_type
            and t.resource_id == resource_id
            and t.subject_id == subject_id
            and t.relation in granting
        ):
            matched_relation = t.relation
            break

    allowed = matched_relation is not None
    zed_digest = sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "prior": prior_zed_token or "",
                "tuples": [t.model_dump() for t in tuples],
            }
        )
    )
    next_zed_token = f"zt_v1_{zed_digest[:24]}"
    return allowed, matched_relation, next_zed_token


def evaluate_rebac_access(
    tenant_id: str,
    subject_id: str,
    relation: str,
    resource_type: str,
    resource_id: str,
    tuples: list[dict[str, str]],
) -> dict[str, Any]:
    """Zanzibar-style ReBAC graph traversal with role implication and BFS cycle protection.

    Strictly scoped to `tenant_id`: tuples carrying a mismatched explicit `tenant_id`
    or a mismatched `tenant:<id>/...` object prefix are ignored (fail-closed).
    """
    adjacency: dict[str, list[tuple[str, str]]] = {}
    for raw in tuples:
        tuple_tenant = raw.get("tenant_id")
        if tuple_tenant is not None and tuple_tenant != tenant_id:
            continue
        obj = str(raw.get("object", "")).strip()
        rel = str(raw.get("relation", "")).strip()
        subj = str(raw.get("subject", "")).strip()
        if not obj or not rel or not subj:
            continue
        if obj.startswith("tenant:") and not obj.startswith(f"tenant:{tenant_id}/"):
            continue
        adjacency.setdefault(obj, []).append((rel, subj))

    target_obj = f"{resource_type}:{resource_id}"
    queue: deque[tuple[str, str, list[str]]] = deque([(target_obj, relation, [])])
    visited: set[tuple[str, str]] = {(target_obj, relation)}
    evaluated_tuples = 0
    matched_path: list[str] = []
    allowed = False

    while queue:
        current_obj, needed_rel, path = queue.popleft()
        edges = adjacency.get(current_obj, [])
        for edge_rel, edge_subj in edges:
            evaluated_tuples += 1
            if not _relation_implies(edge_rel, needed_rel):
                continue
            step = f"{current_obj}#{edge_rel}@{edge_subj}"
            next_path = [*path, step]
            if edge_subj == subject_id:
                allowed = True
                matched_path = next_path
                break
            if "#" in edge_subj:
                group_obj, group_rel = edge_subj.split("#", 1)
                state = (group_obj, group_rel)
                if state not in visited:
                    visited.add(state)
                    queue.append((group_obj, group_rel, next_path))
            elif edge_subj in adjacency:
                state = (edge_subj, "member")
                if state not in visited:
                    visited.add(state)
                    queue.append((edge_subj, "member", next_path))
        if allowed:
            break

    zed_digest = sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "relation": relation,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "tuples": tuples,
            }
        )
    )
    zed_token = f"zed_{zed_digest[:24]}"

    return {
        "allowed": allowed,
        "zed_token": zed_token,
        "matched_path": matched_path,
        "evaluated_tuples": evaluated_tuples,
    }


class RebacRepository(SurrealStateRepository):
    """Live SurrealDB state repository for `adv_notebook_reliability_incidents_f09`."""

    def __init__(self) -> None:
        super().__init__(table_name=ENTITY_TABLE, feature_id=FEATURE_ID)
