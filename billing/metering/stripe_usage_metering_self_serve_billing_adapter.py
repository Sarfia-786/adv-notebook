"""SurrealDB repository, entitlement engine, immutable usage ledger, and webhook verifier for R41-F20."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from typing import Any

from billing.metering.stripe_usage_metering_self_serve_billing_schema import (
    FEATURE_ID,
    TABLE_NAME,
    UsageEventInput,
)
from core.prod_kernel import SurrealStateRepository, utc_now_iso
from open_notebook.exceptions import InvalidInputError

# Server-authoritative meter unit price catalog (USD per unit).
# When a usage event references a cataloged meter_name, the server enforces this
# rate instead of trusting a client-supplied unit_cost_usd.
METER_UNIT_PRICES_USD: dict[str, float] = {
    "llm_tokens_1k": 0.002,
    "tokens_1k": 0.002,
    "embedding_tokens_1k": 0.0004,
    "storage_gb": 0.10,
    "pdf_export": 0.05,
    "api_calls": 0.0005,
    "ocr_page": 0.02,
    "audio_minute": 0.015,
    "query_units": 0.001,
}


@dataclass(frozen=True)
class PlanEntitlementSpec:
    """Immutable self-serve billing tier entitlement definition."""

    plan_tier: str
    quota_units: float
    monthly_price_usd: float
    per_seat: bool
    custom_pricing: bool
    pricing_label: str


PLAN_ENTITLEMENTS: dict[str, PlanEntitlementSpec] = {
    "free": PlanEntitlementSpec(
        plan_tier="free",
        quota_units=1000.0,
        monthly_price_usd=0.0,
        per_seat=False,
        custom_pricing=False,
        pricing_label="$0/mo",
    ),
    "pro": PlanEntitlementSpec(
        plan_tier="pro",
        quota_units=50000.0,
        monthly_price_usd=18.0,
        per_seat=False,
        custom_pricing=False,
        pricing_label="$18/mo",
    ),
    "team": PlanEntitlementSpec(
        plan_tier="team",
        quota_units=250000.0,
        monthly_price_usd=45.0,
        per_seat=True,
        custom_pricing=False,
        pricing_label="$45/seat/mo",
    ),
    "enterprise": PlanEntitlementSpec(
        plan_tier="enterprise",
        quota_units=5000000.0,
        monthly_price_usd=0.0,
        per_seat=True,
        custom_pricing=True,
        pricing_label="custom/seat",
    ),
}


@dataclass(frozen=True)
class EntitlementEvaluation:
    """Result of windowed usage aggregation and plan entitlement evaluation."""

    plan_tier: str
    quota_units: float
    total_usage_units: float
    added_usage_units: float
    remaining_quota_units: float
    overage_units: float
    quota_utilization_pct: float
    over_quota: bool
    base_subscription_usd: float
    metered_usage_cost_usd: float
    added_usage_cost_usd: float
    estimated_total_usd: float
    custom_pricing: bool
    meter_breakdown: dict[str, float]
    event_count: int
    status: str


def resolve_meter_unit_price_usd(meter_name: str, client_unit_cost_usd: float) -> float:
    """Resolve effective USD unit cost using the server-side catalog when present."""
    canonical = meter_name.strip().lower()
    if canonical in METER_UNIT_PRICES_USD:
        return METER_UNIT_PRICES_USD[canonical]
    return client_unit_cost_usd


def verify_billing_webhook_signature(
    payload_bytes: bytes, signature_hex: str, secret: str
) -> bool:
    """Verify a Stripe-style HMAC-SHA256 webhook signature using constant-time comparison."""
    if not secret or not signature_hex:
        return False
    normalized = signature_hex.strip().lower()
    if normalized.startswith("v1="):
        normalized = normalized[3:]
    elif normalized.startswith("sha256="):
        normalized = normalized[7:]
    if not normalized:
        return False
    expected = hmac.new(
        secret.encode("utf-8"), payload_bytes, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, normalized)


def evaluate_usage_entitlement(
    *,
    plan_tier: str,
    seat_count: int,
    usage_events: list[UsageEventInput],
    existing_meter_breakdown: dict[str, float] | None = None,
    existing_usage_units: float = 0.0,
    existing_usage_cost_usd: float = 0.0,
    existing_event_count: int = 0,
) -> EntitlementEvaluation:
    """Aggregate windowed usage events and evaluate plan entitlements and costs."""
    spec = PLAN_ENTITLEMENTS.get(plan_tier)
    if spec is None:
        raise InvalidInputError(f"Unsupported billing plan tier: '{plan_tier}'.")

    breakdown: dict[str, float] = {
        k: float(v) for k, v in (existing_meter_breakdown or {}).items()
    }
    added_units = 0.0
    added_cost = 0.0
    for event in usage_events:
        effective_unit_cost = resolve_meter_unit_price_usd(
            event.meter_name, event.unit_cost_usd
        )
        added_units += event.quantity
        added_cost += event.quantity * effective_unit_cost
        breakdown[event.meter_name] = round(
            breakdown.get(event.meter_name, 0.0) + event.quantity, 6
        )

    total_units = round(existing_usage_units + added_units, 6)
    total_usage_cost = round(existing_usage_cost_usd + added_cost, 6)
    remaining = round(max(0.0, spec.quota_units - total_units), 6)
    overage = round(max(0.0, total_units - spec.quota_units), 6)
    utilization_pct = (
        round((total_units / spec.quota_units) * 100.0, 2)
        if spec.quota_units > 0.0
        else 100.0
    )
    over_quota = total_units > spec.quota_units
    base_subscription = round(
        spec.monthly_price_usd * float(seat_count)
        if spec.per_seat
        else spec.monthly_price_usd,
        2,
    )
    estimated_total = round(base_subscription + total_usage_cost, 6)
    status: str = "over_quota" if over_quota else "active"

    return EntitlementEvaluation(
        plan_tier=spec.plan_tier,
        quota_units=spec.quota_units,
        total_usage_units=total_units,
        added_usage_units=round(added_units, 6),
        remaining_quota_units=remaining,
        overage_units=overage,
        quota_utilization_pct=utilization_pct,
        over_quota=over_quota,
        base_subscription_usd=base_subscription,
        metered_usage_cost_usd=total_usage_cost,
        added_usage_cost_usd=round(added_cost, 6),
        estimated_total_usd=estimated_total,
        custom_pricing=spec.custom_pricing,
        meter_breakdown=breakdown,
        event_count=existing_event_count + len(usage_events),
        status=status,
    )


class ImmutableUsageLedger:
    """Append-only usage ledger that records consumed billing units without refunds."""

    def __init__(self, feature_id: str = FEATURE_ID) -> None:
        self.feature_id = feature_id
        self._entries: list[dict[str, Any]] = []

    def record(
        self,
        *,
        tenant_id: str,
        run_id: str,
        units: float,
        idempotency_key: str,
        billing_period: str = "",
        cost_usd: float = 0.0,
    ) -> dict[str, Any]:
        """Append an immutable usage metering record (never decremented on delete)."""
        entry: dict[str, Any] = {
            "tenant_id": tenant_id,
            "feature_id": self.feature_id,
            "run_id": run_id,
            "units": round(max(0.0, float(units)), 6),
            "cost_usd": round(max(0.0, float(cost_usd)), 6),
            "billing_period": billing_period,
            "idempotency_key": idempotency_key,
            "recorded_at": utc_now_iso(),
        }
        self._entries.append(entry)
        return dict(entry)

    def entries_for_tenant(self, tenant_id: str) -> list[dict[str, Any]]:
        return [dict(e) for e in self._entries if e["tenant_id"] == tenant_id]

    def total_units_for_tenant(self, tenant_id: str) -> float:
        return round(
            sum(
                float(e["units"]) for e in self._entries if e["tenant_id"] == tenant_id
            ),
            6,
        )

    def snapshot(self) -> list[dict[str, Any]]:
        return [dict(e) for e in self._entries]

    @property
    def count(self) -> int:
        return len(self._entries)


class BillingMeteringRepository(SurrealStateRepository):
    """Live SurrealDB repository for `adv_notebook_billing_entitlements_f20`."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
        self.usage_ledger = ImmutableUsageLedger(feature_id=FEATURE_ID)
