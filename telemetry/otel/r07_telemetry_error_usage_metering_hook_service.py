"""Execution service for R41-F11 (R07 Telemetry, Error & Usage Metering Hook)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator, Sequence
from typing import Any, Optional

from api.auth_guard import ProdAuthError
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
from telemetry.otel.r07_telemetry_error_usage_metering_hook_adapter import (
    TelemetryOtelRepository,
    apply_head_tail_sampling,
)
from telemetry.otel.r07_telemetry_error_usage_metering_hook_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TelemetryCreateRequest,
    TelemetryListResponse,
    TelemetryRunResponse,
    TelemetryUpdateRequest,
)


class TelemetryOtelService:
    """Tenant-isolated adaptive telemetry & SLO metering service."""

    def __init__(self, repository: Optional[TelemetryOtelRepository] = None) -> None:
        self.repository = repository or TelemetryOtelRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> TelemetryRunResponse:
        p = json.loads(record.payload_json)
        return TelemetryRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            window_name=str(p.get("window_name", "")),
            total_span_count=int(p.get("total_span_count", 0)),
            retained_span_count=int(p.get("retained_span_count", 0)),
            tail_retained_error_or_anomaly_count=int(
                p.get("tail_retained_error_or_anomaly_count", 0)
            ),
            total_cost_usd=float(p.get("total_cost_usd", 0.0)),
            p95_latency_ms=float(p.get("p95_latency_ms", 0.0)),
            slo_budget_remaining_pct=float(p.get("slo_budget_remaining_pct", 100.0)),
            retained_spans=list(p.get("retained_spans", [])),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def ingest_window(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: TelemetryCreateRequest,
    ) -> tuple[TelemetryRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier telemetry window."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        retained, anomalies, total_cost, p95, retained_spans = apply_head_tail_sampling(
            spans=request.spans,
            head_sample_rate=request.head_sample_rate,
            high_latency_threshold_ms=request.high_latency_threshold_ms,
            cost_anomaly_threshold_usd=request.cost_anomaly_threshold_usd,
        )
        error_rate = anomalies / float(max(1, len(request.spans)))
        slo_remaining = round(max(0.0, 100.0 * (1.0 - error_rate)), 2)
        status = "alerting" if anomalies > 0 else "open"
        run_id = f"r07-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "window_name": request.window_name,
            "total_span_count": len(request.spans),
            "retained_span_count": retained,
            "tail_retained_error_or_anomaly_count": anomalies,
            "total_cost_usd": total_cost,
            "p95_latency_ms": p95,
            "slo_budget_remaining_pct": slo_remaining,
            "retained_spans": retained_spans,
            "metadata": request.metadata,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=status,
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
                status=status,
                payload_json=payload_json,
                audit_checksum=checksum,
                version=1,
                created_at=now,
                updated_at=now,
            )
        )
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=saved.id,
            units=max(1, retained),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                saved, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def get_window(self, *, tenant_id: str, run_id: str) -> TelemetryRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Telemetry window '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_windows(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> TelemetryListResponse:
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
        return TelemetryListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_window(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: TelemetryUpdateRequest,
        actor_roles: Sequence[str] = (),
    ) -> TelemetryRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Telemetry window '{run_id}' not found.")
        p = json.loads(existing.payload_json)
        is_admin = "admin" in {r.strip().lower() for r in actor_roles if r}
        retained_spans = list(p.get("retained_spans", []))
        if retained_spans:
            err_count = sum(1 for sp in retained_spans if sp.get("is_error"))
            computed_slo = round(
                max(
                    0.0,
                    100.0 * (1.0 - (err_count / float(max(1, len(retained_spans))))),
                ),
                2,
            )
            current_slo = min(
                float(p.get("slo_budget_remaining_pct", computed_slo)),
                computed_slo,
            )
        else:
            current_slo = float(p.get("slo_budget_remaining_pct", 100.0))

        if request.slo_budget_remaining_pct is not None:
            if not is_admin and request.slo_budget_remaining_pct > current_slo:
                raise ProdAuthError(
                    status_code=403,
                    code="FORBIDDEN_SLO_OVERRIDE",
                    detail="Non-admin callers cannot increase slo_budget_remaining_pct.",
                )
            p["slo_budget_remaining_pct"] = request.slo_budget_remaining_pct
        elif not is_admin:
            p["slo_budget_remaining_pct"] = current_slo
        next_status = request.status_override or existing.status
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
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def delete_window(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_window(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "otel.sampled",
                {
                    "total_span_count": run.total_span_count,
                    "retained_span_count": run.retained_span_count,
                },
            ),
            (
                "slo.evaluated",
                {
                    "tail_anomalies": run.tail_retained_error_or_anomaly_count,
                    "slo_budget_remaining_pct": run.slo_budget_remaining_pct,
                },
            ),
            (
                "window.sealed",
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
        }


_DEFAULT_SERVICE: Optional[TelemetryOtelService] = None


def get_telemetry_service() -> TelemetryOtelService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = TelemetryOtelService()
    return _DEFAULT_SERVICE
