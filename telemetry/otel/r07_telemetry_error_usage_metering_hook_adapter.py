"""SurrealDB repository & head+tail adaptive trace sampler for R41-F11."""

from __future__ import annotations

import math
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from telemetry.otel.r07_telemetry_error_usage_metering_hook_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    TraceSpanInput,
)

MAX_RETAINED_SPANS = 100


def apply_head_tail_sampling(
    *,
    spans: list[TraceSpanInput],
    head_sample_rate: float,
    high_latency_threshold_ms: float,
    cost_anomaly_threshold_usd: float,
) -> tuple[int, int, float, float, list[dict[str, Any]]]:
    """Deterministic head + tail adaptive sampling preserving 100% of error, high-latency, and cost anomalies.

    Returns ``(retained_count, tail_anomaly_count, total_cost_usd, p95_latency_ms, retained_spans)``
    where ``retained_spans`` is bounded to ``MAX_RETAINED_SPANS`` (100).
    """
    retained = 0
    tail_anomalies = 0
    total_cost = 0.0
    durations: list[float] = []
    retained_spans: list[dict[str, Any]] = []

    for s in spans:
        durations.append(s.duration_ms)
        total_cost += s.cost_usd
        is_anomaly = (
            s.is_error
            or s.duration_ms >= high_latency_threshold_ms
            or s.cost_usd >= cost_anomaly_threshold_usd
        )
        if is_anomaly:
            retained += 1
            tail_anomalies += 1
            if len(retained_spans) < MAX_RETAINED_SPANS:
                retained_spans.append(
                    {
                        "span_id": s.span_id,
                        "operation": s.operation,
                        "duration_ms": s.duration_ms,
                        "is_error": s.is_error,
                        "cost_usd": s.cost_usd,
                        "sampling_reason": "tail_anomaly",
                    }
                )
        else:
            bucket = int(sha256_hex(s.span_id)[:8], 16) / float(0xFFFFFFFF)
            if bucket <= head_sample_rate:
                retained += 1
                if len(retained_spans) < MAX_RETAINED_SPANS:
                    retained_spans.append(
                        {
                            "span_id": s.span_id,
                            "operation": s.operation,
                            "duration_ms": s.duration_ms,
                            "is_error": s.is_error,
                            "cost_usd": s.cost_usd,
                            "sampling_reason": "head_sample",
                        }
                    )

    durations.sort()
    idx = min(len(durations) - 1, max(0, math.ceil(0.95 * len(durations)) - 1))
    p95 = round(durations[idx], 3) if durations else 0.0
    return retained, tail_anomalies, round(total_cost, 6), p95, retained_spans


class TelemetryOtelRepository(SurrealStateRepository):
    """Live SurrealDB repository for `adv_notebook_telemetry_slo_windows_f11`."""

    def __init__(self) -> None:
        super().__init__(table_name=ENTITY_TABLE, feature_id=FEATURE_ID)
