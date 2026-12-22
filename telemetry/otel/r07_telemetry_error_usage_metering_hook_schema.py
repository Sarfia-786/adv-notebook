"""Versioned Pydantic v2 schemas for R41-F11 (R07 Telemetry, Error & Usage Metering Hook)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F11"
ENTITY_TABLE = "adv_notebook_telemetry_slo_windows_f11"
EVENT_TYPE = "com.strataiq.r41.r07_telemetry_error_usage_metering_hook.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r07-telemetry-error-usage-metering-hook"
ALIAS_ROUTE = "/api/v2/adv_notebook/telemetry"
CONTRACT_VERSION = "contracts.telemetry.otel.v1"


class TraceSpanInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    span_id: str = Field(..., min_length=1, max_length=64)
    operation: str = Field(..., min_length=1, max_length=128)
    duration_ms: float = Field(..., ge=0.0, le=600000.0)
    is_error: bool = False
    cost_usd: float = Field(default=0.0, ge=0.0, le=10000.0)


class TelemetryCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["contracts.telemetry.otel.v1", "internal.core.v1"] = (
        "contracts.telemetry.otel.v1"
    )
    window_name: str = Field(..., min_length=1, max_length=128)
    head_sample_rate: float = Field(default=0.1, ge=0.0, le=1.0)
    high_latency_threshold_ms: float = Field(default=500.0, gt=0.0)
    cost_anomaly_threshold_usd: float = Field(default=1.0, gt=0.0)
    spans: list[TraceSpanInput] = Field(..., min_length=1, max_length=256)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TelemetryUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    status_override: Optional[Literal["open", "sealed", "alerting"]] = None
    slo_budget_remaining_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)


class TelemetryRunResponse(BaseModel):
    schema_version: str = "contracts.telemetry.otel.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    window_name: str
    total_span_count: int
    retained_span_count: int
    tail_retained_error_or_anomaly_count: int
    total_cost_usd: float
    p95_latency_ms: float
    slo_budget_remaining_pct: float
    retained_spans: list[dict[str, Any]] = Field(default_factory=list)
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class TelemetryListResponse(BaseModel):
    schema_version: str = "contracts.telemetry.otel.v1"
    tenant_id: str
    items: list[TelemetryRunResponse]
    total: int
