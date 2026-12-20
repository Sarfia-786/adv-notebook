"""Versioned Pydantic v2 schemas for R41-F20 (Stripe/Usage Metering & Self-Serve Billing)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F20"
CONTRACT_VERSION = "contracts.telemetry.otel.v1"
TABLE_NAME = "adv_notebook_billing_entitlements_f20"
ENTITY_TABLE = TABLE_NAME
CANONICAL_ROUTE = "/api/v2/adv_notebook/stripe-usage-metering-self-serve-billing"
ALIAS_ROUTE = "/api/v2/adv_notebook/billing-metering"
EVENT_TYPE = "com.strataiq.r41.stripe_usage_metering_self_serve_billing.v1"


class UsageEventInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    meter_name: str = Field(..., min_length=1, max_length=64)
    quantity: float = Field(..., gt=0.0, le=10000000.0)
    unit_cost_usd: float = Field(default=0.0, ge=0.0, le=1000.0)


class BillingCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["contracts.telemetry.otel.v1", "internal.core.v1"] = (
        "contracts.telemetry.otel.v1"
    )
    plan_tier: Literal["free", "pro", "team", "enterprise"] = "pro"
    seat_count: int = Field(default=1, ge=1, le=10000)
    billing_period: str = Field(default="2026-12", min_length=4, max_length=32)
    usage_events: list[UsageEventInput] = Field(..., min_length=1, max_length=500)
    stripe_customer_ref: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class BillingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    plan_tier: Optional[Literal["free", "pro", "team", "enterprise"]] = None
    seat_count: Optional[int] = Field(default=None, ge=1, le=10000)
    additional_usage_events: list[UsageEventInput] = Field(default_factory=list)
    status_override: Optional[
        Literal["active", "past_due", "canceled", "over_quota"]
    ] = None


class BillingRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    plan_tier: str
    seat_count: int
    billing_period: str
    stripe_customer_ref: Optional[str] = None
    quota_units: float
    total_usage_units: float
    remaining_quota_units: float
    overage_units: float
    quota_utilization_pct: float
    over_quota: bool
    base_subscription_usd: float
    metered_usage_cost_usd: float
    estimated_total_usd: float
    custom_pricing: bool = False
    meter_breakdown: dict[str, float] = Field(default_factory=dict)
    event_count: int
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class BillingListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    tenant_id: str
    items: list[BillingRunResponse]
    total: int
