"""SurrealDB repository and launch gate evaluation engine for R41-F80."""

from __future__ import annotations

import json
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.final_launch_readiness.final_launch_readiness_schema import (
    FEATURE_ID,
    TABLE_NAME,
    LaunchGateCheck,
)


def evaluate_final_launch_readiness(
    *,
    run_id: str,
    tenant_id: str,
    release_version: str,
    completed_feature_count: int,
    gates: list[LaunchGateCheck],
) -> dict[str, Any]:
    """Evaluate final launch readiness gates and compute deterministic checksum."""
    failed_critical_gates: list[str] = [
        gate.gate_name for gate in gates if gate.critical and not gate.passed
    ]
    completion_pct = round((completed_feature_count / 80.0) * 100.0, 2)
    launch_approved = completed_feature_count == 80 and len(failed_critical_gates) == 0

    canonical = {
        "release_version": release_version,
        "completed_feature_count": completed_feature_count,
        "completion_pct": completion_pct,
        "failed_critical_gates": failed_critical_gates,
        "launch_approved": launch_approved,
        "gates": [gate.model_dump(mode="json") for gate in gates],
    }
    readiness_sha256 = sha256_hex(json.dumps(canonical, sort_keys=True))

    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "release_version": release_version,
        "completed_feature_count": completed_feature_count,
        "completion_pct": completion_pct,
        "failed_critical_gates": failed_critical_gates,
        "launch_approved": launch_approved,
        "readiness_sha256": readiness_sha256,
    }


class FinalLaunchReadinessRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F80."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
