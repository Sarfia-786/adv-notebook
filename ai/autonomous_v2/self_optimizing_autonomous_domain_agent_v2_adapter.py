"""SurrealDB repository and DAG planning helpers for R41-F35."""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence

from ai.autonomous_v2.self_optimizing_autonomous_domain_agent_v2_schema import (
    FEATURE_ID,
    TABLE_NAME,
    PlanStepInput,
)
from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError

SPINUP_SLA_MS = 1500.0


def validate_and_order_plan_dag(steps: Sequence[PlanStepInput]) -> list[str]:
    """Validate plan dependencies and return deterministic topological order via Kahn's algorithm.

    Raises InvalidInputError on duplicate step IDs, unknown dependencies, or cycles.
    """
    adj: dict[str, list[str]] = {}
    in_degree: dict[str, int] = {}

    for step in steps:
        if step.step_id in in_degree:
            raise InvalidInputError(f"Duplicate plan step_id '{step.step_id}'.")
        in_degree[step.step_id] = 0
        adj[step.step_id] = []

    for step in steps:
        seen_deps: set[str] = set()
        for dep in step.depends_on:
            if dep not in in_degree:
                raise InvalidInputError(
                    f"Unknown dependency '{dep}' referenced by step '{step.step_id}'."
                )
            if dep in seen_deps:
                continue
            seen_deps.add(dep)
            adj[dep].append(step.step_id)
            in_degree[step.step_id] += 1

    queue: deque[str] = deque(
        sorted(step_id for step_id, deg in in_degree.items() if deg == 0)
    )
    execution_order: list[str] = []

    while queue:
        node = queue.popleft()
        execution_order.append(node)
        for neighbor in sorted(adj[node]):
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    if len(execution_order) != len(in_degree):
        raise InvalidInputError("Plan contains a cycle and violates DAG constraint.")

    return execution_order


def enforce_step_budget(steps: Sequence[PlanStepInput], max_steps: int) -> None:
    """Ensure the number of plan steps does not exceed max_steps."""
    if len(steps) > max_steps:
        raise InvalidInputError(
            f"Plan step count ({len(steps)}) exceeds max_steps budget ({max_steps})."
        )


def is_spinup_sla_met(sandbox_spinup_ms: float) -> bool:
    """Return True when sandbox spin-up latency is strictly under the 1500ms SLA."""
    return sandbox_spinup_ms < SPINUP_SLA_MS


def compute_plan_digest(
    *,
    tenant_id: str,
    agent_name: str,
    goal: str,
    max_steps: int,
    sandbox_spinup_ms: float,
    steps: Sequence[PlanStepInput],
    execution_order: Sequence[str],
) -> str:
    """Compute a deterministic SHA-256 digest for the validated autonomous agent plan."""
    normalized_steps = sorted(
        (
            {
                "step_id": step.step_id,
                "action": step.action,
                "depends_on": sorted(set(step.depends_on)),
            }
            for step in steps
        ),
        key=lambda item: str(item["step_id"]),
    )
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "agent_name": agent_name,
                "goal": goal,
                "max_steps": max_steps,
                "sandbox_spinup_ms": sandbox_spinup_ms,
                "steps": normalized_steps,
                "execution_order": list(execution_order),
            }
        )
    )


class AutonomousAgentV2Repository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F35 autonomous domain agent v2 runs."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
