"""SurrealDB repository and synthesis A/B gate evaluator for R41-F75."""

from __future__ import annotations

import json
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.synthesis_evals.synthesis_evals_schema import (
    FEATURE_ID,
    TABLE_NAME,
    EvalVariantMetrics,
)


def evaluate_synthesis_ab_gate(
    *,
    run_id: str,
    tenant_id: str,
    baseline: EvalVariantMetrics,
    candidate: EvalVariantMetrics,
    max_hallucination_regression: float,
) -> dict[str, Any]:
    """Evaluate candidate vs baseline synthesis metrics against promotion gate."""
    precision_delta = round(
        candidate.citation_precision - baseline.citation_precision, 6
    )
    hallucination_delta = round(
        candidate.hallucination_rate - baseline.hallucination_rate, 6
    )
    latency_delta_ms = round(candidate.latency_ms - baseline.latency_ms, 3)

    blocking_reasons: list[str] = []
    if precision_delta < 0.0:
        blocking_reasons.append(
            f"citation_precision_regressed ({precision_delta:+.6f} < 0.0)"
        )
    if hallucination_delta > max_hallucination_regression:
        blocking_reasons.append(
            "hallucination_rate_exceeds_threshold "
            f"({hallucination_delta:+.6f} > {max_hallucination_regression:.6f})"
        )

    promote_candidate = (
        precision_delta >= 0.0 and hallucination_delta <= max_hallucination_regression
    )

    canonical_payload = {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "baseline_variant_id": baseline.variant_id,
        "candidate_variant_id": candidate.variant_id,
        "baseline_citation_precision": baseline.citation_precision,
        "candidate_citation_precision": candidate.citation_precision,
        "baseline_hallucination_rate": baseline.hallucination_rate,
        "candidate_hallucination_rate": candidate.hallucination_rate,
        "baseline_latency_ms": baseline.latency_ms,
        "candidate_latency_ms": candidate.latency_ms,
        "max_hallucination_regression": max_hallucination_regression,
        "precision_delta": precision_delta,
        "hallucination_delta": hallucination_delta,
        "latency_delta_ms": latency_delta_ms,
        "promote_candidate": promote_candidate,
        "blocking_reasons": blocking_reasons,
    }
    eval_sha256 = sha256_hex(json.dumps(canonical_payload, sort_keys=True))

    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "baseline_variant_id": baseline.variant_id,
        "candidate_variant_id": candidate.variant_id,
        "precision_delta": precision_delta,
        "hallucination_delta": hallucination_delta,
        "latency_delta_ms": latency_delta_ms,
        "promote_candidate": promote_candidate,
        "blocking_reasons": blocking_reasons,
        "eval_sha256": eval_sha256,
    }


class SynthesisEvalsRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F75."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
