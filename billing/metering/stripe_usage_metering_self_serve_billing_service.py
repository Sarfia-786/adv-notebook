"""Execution service for R41-F20 (Stripe/Usage Metering & Self-Serve Billing)."""

from __future__ import annotations

import json
import math
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from billing.metering.stripe_usage_metering_self_serve_billing_adapter import (
    BillingMeteringRepository,
    evaluate_usage_entitlement,
    verify_billing_webhook_signature,
)
from billing.metering.stripe_usage_metering_self_serve_billing_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    BillingCreateRequest,
    BillingListResponse,
    BillingRunResponse,
    BillingUpdateRequest,
)
from core.prod_kernel import (
    GENESIS_CHECKSUM,
    CloudEventEnvelope,
    PersistedFeatureRecord,
    canonical_json,
    compute_audit_checksum,
    sha256_hex,
    utc_now_iso,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class BillingMeteringService:
    """Tenant-isolated Stripe usage metering and self-serve billing entitlement service."""

    def __init__(self, repository: Optional[BillingMeteringRepository] = None) -> None:
        self.repository = repository or BillingMeteringRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> BillingRunResponse:
        p: dict[str, Any] = json.loads(record.payload_json)
        raw_breakdown = p.get("meter_breakdown", {})
        meter_breakdown: dict[str, float] = (
            {str(k): float(v) for k, v in raw_breakdown.items()}
            if isinstance(raw_breakdown, dict)
            else {}
        )
        stripe_ref_raw = p.get("stripe_customer_ref")
        stripe_customer_ref: Optional[str] = (
            str(stripe_ref_raw) if stripe_ref_raw is not None else None
        )
        return BillingRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            plan_tier=str(p.get("plan_tier", "pro")),
            seat_count=int(p.get("seat_count", 1)),
            billing_period=str(p.get("billing_period", "2026-12")),
            stripe_customer_ref=stripe_customer_ref,
            quota_units=float(p.get("quota_units", 0.0)),
            total_usage_units=float(p.get("total_usage_units", 0.0)),
            remaining_quota_units=float(p.get("remaining_quota_units", 0.0)),
            overage_units=float(p.get("overage_units", 0.0)),
            quota_utilization_pct=float(p.get("quota_utilization_pct", 0.0)),
            over_quota=bool(p.get("over_quota", False)),
            base_subscription_usd=float(p.get("base_subscription_usd", 0.0)),
            metered_usage_cost_usd=float(p.get("metered_usage_cost_usd", 0.0)),
            estimated_total_usd=float(p.get("estimated_total_usd", 0.0)),
            custom_pricing=bool(p.get("custom_pricing", False)),
            meter_breakdown=meter_breakdown,
            event_count=int(p.get("event_count", 0)),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_entitlement(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: BillingCreateRequest,
    ) -> tuple[BillingRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier billing entitlement."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        evaluation = evaluate_usage_entitlement(
            plan_tier=request.plan_tier,
            seat_count=request.seat_count,
            usage_events=request.usage_events,
        )
        run_id = f"r41f20-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "plan_tier": evaluation.plan_tier,
            "seat_count": request.seat_count,
            "billing_period": request.billing_period,
            "stripe_customer_ref": request.stripe_customer_ref,
            "quota_units": evaluation.quota_units,
            "total_usage_units": evaluation.total_usage_units,
            "remaining_quota_units": evaluation.remaining_quota_units,
            "overage_units": evaluation.overage_units,
            "quota_utilization_pct": evaluation.quota_utilization_pct,
            "over_quota": evaluation.over_quota,
            "base_subscription_usd": evaluation.base_subscription_usd,
            "metered_usage_cost_usd": evaluation.metered_usage_cost_usd,
            "estimated_total_usd": evaluation.estimated_total_usd,
            "custom_pricing": evaluation.custom_pricing,
            "meter_breakdown": evaluation.meter_breakdown,
            "event_count": evaluation.event_count,
            "metadata": request.metadata,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=evaluation.status,
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        saved = await self.repository.create(
            PersistedFeatureRecord(
                id=run_id,
                tenant_id=tenant_id,
                idempotency_key=clean_key,
                request_fingerprint=fingerprint,
                status=evaluation.status,
                payload_json=payload_json,
                audit_checksum=checksum,
                version=1,
                created_at=now,
                updated_at=now,
            )
        )
        self.repository.usage_ledger.record(
            tenant_id=tenant_id,
            run_id=saved.id,
            units=evaluation.total_usage_units,
            idempotency_key=clean_key,
            billing_period=request.billing_period,
            cost_usd=evaluation.metered_usage_cost_usd,
        )
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=saved.id,
            units=max(1, int(math.ceil(evaluation.total_usage_units))),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                saved, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def get_entitlement(
        self, *, tenant_id: str, run_id: str
    ) -> BillingRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Billing entitlement '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_entitlements(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> BillingListResponse:
        t0 = time.perf_counter()
        records = await self.repository.list_by_tenant(
            tenant_id,
            limit=min(max(limit, 1), 200),
            offset=max(offset, 0),
            status=status,
        )
        total_count = await self.repository.count_by_tenant(tenant_id, status=status)
        elapsed = (time.perf_counter() - t0) * 1000.0
        items = [self._to_response(r, latency_ms=elapsed) for r in records]
        return BillingListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_entitlement(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: BillingUpdateRequest,
    ) -> BillingRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Billing entitlement '{run_id}' not found.")

        p: dict[str, Any] = json.loads(existing.payload_json)
        next_plan_tier: str = request.plan_tier or str(p.get("plan_tier", "pro"))
        next_seat_count: int = (
            request.seat_count
            if request.seat_count is not None
            else int(p.get("seat_count", 1))
        )
        raw_breakdown = p.get("meter_breakdown", {})
        existing_breakdown: dict[str, float] = (
            {str(k): float(v) for k, v in raw_breakdown.items()}
            if isinstance(raw_breakdown, dict)
            else {}
        )
        evaluation = evaluate_usage_entitlement(
            plan_tier=next_plan_tier,
            seat_count=next_seat_count,
            usage_events=request.additional_usage_events,
            existing_meter_breakdown=existing_breakdown,
            existing_usage_units=float(p.get("total_usage_units", 0.0)),
            existing_usage_cost_usd=float(p.get("metered_usage_cost_usd", 0.0)),
            existing_event_count=int(p.get("event_count", 0)),
        )

        next_status: str
        if request.status_override is not None:
            next_status = request.status_override
        elif existing.status in ("past_due", "canceled"):
            next_status = existing.status
        else:
            next_status = evaluation.status

        p["plan_tier"] = evaluation.plan_tier
        p["seat_count"] = next_seat_count
        p["quota_units"] = evaluation.quota_units
        p["total_usage_units"] = evaluation.total_usage_units
        p["remaining_quota_units"] = evaluation.remaining_quota_units
        p["overage_units"] = evaluation.overage_units
        p["quota_utilization_pct"] = evaluation.quota_utilization_pct
        p["over_quota"] = evaluation.over_quota
        p["base_subscription_usd"] = evaluation.base_subscription_usd
        p["metered_usage_cost_usd"] = evaluation.metered_usage_cost_usd
        p["estimated_total_usd"] = evaluation.estimated_total_usd
        p["custom_pricing"] = evaluation.custom_pricing
        p["meter_breakdown"] = evaluation.meter_breakdown
        p["event_count"] = evaluation.event_count

        payload_json = canonical_json(p)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=next_status,
            version=existing.version + 1,
            payload_json=payload_json,
            previous_checksum=existing.audit_checksum,
        )
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=next_status,
            payload_json=payload_json,
            audit_checksum=checksum,
        )
        if evaluation.added_usage_units > 0.0:
            update_key = f"{existing.idempotency_key}:v{updated.version}"
            billing_period = str(p.get("billing_period", "2026-12"))
            self.repository.usage_ledger.record(
                tenant_id=tenant_id,
                run_id=run_id,
                units=evaluation.added_usage_units,
                idempotency_key=update_key,
                billing_period=billing_period,
                cost_usd=evaluation.added_usage_cost_usd,
            )
            await self.repository.record_immutable_usage(
                tenant_id=tenant_id,
                run_id=run_id,
                units=max(1, int(math.ceil(evaluation.added_usage_units))),
                idempotency_key=update_key,
            )
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def delete_entitlement(
        self, *, tenant_id: str, run_id: str
    ) -> dict[str, Any]:
        """Soft-delete the entitlement record ONLY; never refunds consumed usage in the ledger."""
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_entitlement(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "billing.usage.metered",
                {
                    "plan_tier": run.plan_tier,
                    "billing_period": run.billing_period,
                    "total_usage_units": run.total_usage_units,
                    "event_count": run.event_count,
                },
            ),
            (
                "billing.entitlement.evaluated",
                {
                    "quota_units": run.quota_units,
                    "remaining_quota_units": run.remaining_quota_units,
                    "over_quota": run.over_quota,
                    "estimated_total_usd": run.estimated_total_usd,
                },
            ),
            (
                "billing.entitlement.settled",
                {
                    "status": run.status,
                    "version": run.version,
                    "audit_checksum": run.audit_checksum,
                },
            ),
        ]
        for stage, details in stages:
            env = CloudEventEnvelope(
                source=CANONICAL_ROUTE,
                type=EVENT_TYPE,
                subject=run.id,
                data={"stage": stage, "tenant_id": tenant_id, **details},
            )
            yield env.to_sse_frame()

    def health_status(self, tenant_id: str) -> dict[str, Any]:
        breaker = self.repository.breaker_for(tenant_id)
        degraded = tenant_id in self.repository.degraded_tenants
        return {
            "feature_id": FEATURE_ID,
            "schema_version": CONTRACT_VERSION,
            "status": "degraded" if degraded else "healthy",
            "circuit_state": breaker.state.value,
            "failure_count": breaker.failure_count,
            "otel_buffered_spans": self.repository.otel_buffer.count,
            "ledger_entries": self.repository.usage_ledger.count,
        }


_DEFAULT_SERVICE: Optional[BillingMeteringService] = None


def get_billing_service() -> BillingMeteringService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = BillingMeteringService()
    return _DEFAULT_SERVICE


def reset_billing_service() -> None:
    global _DEFAULT_SERVICE
    _DEFAULT_SERVICE = None


__all__ = [
    "BillingMeteringService",
    "get_billing_service",
    "reset_billing_service",
    "verify_billing_webhook_signature",
]
