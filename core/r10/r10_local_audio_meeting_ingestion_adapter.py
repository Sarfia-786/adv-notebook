"""Persistence adapter, policy DAG evaluator, and Ed25519 verifier for R41-F05."""

from __future__ import annotations

import heapq
from typing import Optional

from core.prod_kernel import (
    DEFAULT_CONNECT_TIMEOUT_MS,
    DEFAULT_SYNC_TIMEOUT_MS,
    SurrealStateRepository,
    verify_ed25519_signature,
)
from core.r10.r10_local_audio_meeting_ingestion_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    PolicyRuleNode,
)
from open_notebook.exceptions import InvalidInputError


class AudioIngestionRepository(SurrealStateRepository):
    """SurrealDB state repository scoped to `adv_notebook_core_f05_state_f05`."""

    def __init__(
        self,
        *,
        connect_timeout_ms: int = DEFAULT_CONNECT_TIMEOUT_MS,
        sync_timeout_ms: int = DEFAULT_SYNC_TIMEOUT_MS,
        max_retries: int = 3,
    ) -> None:
        super().__init__(
            table_name=ENTITY_TABLE,
            feature_id=FEATURE_ID,
            connect_timeout_ms=connect_timeout_ms,
            sync_timeout_ms=sync_timeout_ms,
            max_retries=max_retries,
        )


def evaluate_policy_dag(
    nodes: list[PolicyRuleNode], *, fail_closed: bool
) -> tuple[list[str], str]:
    """Run deterministic Kahn topological sort and derive the aggregate policy decision.

    Raises `InvalidInputError` on duplicate `rule_id`, unknown dependency, or cycle.
    """
    if not nodes:
        return ([], "allow_default_verified" if fail_closed else "allow")

    node_map: dict[str, PolicyRuleNode] = {}
    for node in nodes:
        if node.rule_id in node_map:
            raise InvalidInputError(
                f"Duplicate policy rule_id '{node.rule_id}' in policy_dag."
            )
        node_map[node.rule_id] = node

    in_degree: dict[str, int] = {rule_id: 0 for rule_id in node_map}
    adjacency: dict[str, list[str]] = {rule_id: [] for rule_id in node_map}

    for node in nodes:
        seen_deps: set[str] = set()
        for dep in node.depends_on:
            if dep not in node_map:
                raise InvalidInputError(
                    f"Policy rule '{node.rule_id}' depends on unknown rule '{dep}'."
                )
            if dep in seen_deps:
                continue
            seen_deps.add(dep)
            adjacency[dep].append(node.rule_id)
            in_degree[node.rule_id] += 1

    ready_heap: list[str] = [rule_id for rule_id, deg in in_degree.items() if deg == 0]
    heapq.heapify(ready_heap)

    ordered: list[str] = []
    while ready_heap:
        current = heapq.heappop(ready_heap)
        ordered.append(current)
        for dependent in adjacency[current]:
            in_degree[dependent] -= 1
            if in_degree[dependent] == 0:
                heapq.heappush(ready_heap, dependent)

    if len(ordered) != len(node_map):
        raise InvalidInputError("Cycle detected in policy_dag.")

    actions = {node_map[rule_id].action for rule_id in ordered}
    if "deny" in actions:
        decision = "deny"
    elif "redact" in actions:
        decision = "redact"
    else:
        decision = "allow"

    return (ordered, decision)


def verify_audio_signature(
    audio_sha256: str,
    public_key_b64: Optional[str],
    signature_b64: Optional[str],
    *,
    fail_closed: bool,
) -> bool:
    """Verify Ed25519 signature over `audio_sha256` UTF-8 bytes when key or sig is provided."""
    key_str = public_key_b64.strip() if public_key_b64 is not None else ""
    sig_str = signature_b64.strip() if signature_b64 is not None else ""

    if not key_str and not sig_str:
        return False

    if not key_str or not sig_str:
        raise InvalidInputError("Ed25519 audio digest signature verification failed.")

    verified = verify_ed25519_signature(
        key_str,
        audio_sha256.encode("utf-8"),
        sig_str,
    )
    if not verified:
        raise InvalidInputError("Ed25519 audio digest signature verification failed.")
    return True
