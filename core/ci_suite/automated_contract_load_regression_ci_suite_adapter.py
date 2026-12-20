"""SurrealDB repository and fail-closed CI quality gate evaluator for R41-F15."""

from __future__ import annotations

from typing import Any

from core.ci_suite.automated_contract_load_regression_ci_suite_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    ContractCheckInput,
)
from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex


def evaluate_ci_quality_gate(
    checks: list[ContractCheckInput],
    max_p95_latency_ms: float,
) -> tuple[bool, int, int, int, list[str], str]:
    """Evaluate contract, load, and regression checks with fail-closed semantics.

    Enforces:
    - `total_passed > 0`
    - `total_failed == 0`
    - `total_skipped == 0`
    - zero `schema_drift_detected` across all suites
    - every check's `p95_latency_ms <= max_p95_latency_ms`

    Returns `(gate_passed, total_passed, total_failed, total_skipped, failure_reasons, snapshot_digest)`.
    """
    total_passed = 0
    total_failed = 0
    total_skipped = 0
    failure_reasons: list[str] = []
    normalized_checks: list[dict[str, Any]] = []

    if not checks:
        failure_reasons.append("no_checks_provided")

    for check in checks:
        total_passed += check.passed
        total_failed += check.failed
        total_skipped += check.skipped

        if check.failed > 0:
            failure_reasons.append(f"{check.suite_name}:failed={check.failed}")
        if check.skipped > 0:
            failure_reasons.append(f"{check.suite_name}:skipped={check.skipped}")
        if check.schema_drift_detected:
            failure_reasons.append(f"{check.suite_name}:schema_drift_detected")
        if check.p95_latency_ms > max_p95_latency_ms:
            failure_reasons.append(
                f"{check.suite_name}:p95_latency_ms={check.p95_latency_ms:.3f}>max={max_p95_latency_ms:.3f}"
            )

        normalized_checks.append(
            {
                "suite_name": check.suite_name,
                "passed": check.passed,
                "failed": check.failed,
                "skipped": check.skipped,
                "p95_latency_ms": round(check.p95_latency_ms, 3),
                "schema_drift_detected": check.schema_drift_detected,
            }
        )

    if total_passed <= 0:
        failure_reasons.append("total_passed_must_be_positive")

    gate_passed = (
        len(failure_reasons) == 0
        and total_passed > 0
        and total_failed == 0
        and total_skipped == 0
    )

    digest_material = canonical_json(
        {
            "max_p95_latency_ms": round(max_p95_latency_ms, 3),
            "checks": sorted(normalized_checks, key=lambda c: str(c["suite_name"])),
            "total_passed": total_passed,
            "total_failed": total_failed,
            "total_skipped": total_skipped,
            "gate_passed": gate_passed,
            "failure_reasons": failure_reasons,
        }
    )
    snapshot_digest = sha256_hex(digest_material)

    return (
        gate_passed,
        total_passed,
        total_failed,
        total_skipped,
        failure_reasons,
        snapshot_digest,
    )


class CiQualityRepository(SurrealStateRepository):
    """Live SurrealDB state repository for `adv_notebook_ci_quality_snapshots_f15`."""

    def __init__(self) -> None:
        super().__init__(table_name=ENTITY_TABLE, feature_id=FEATURE_ID)
