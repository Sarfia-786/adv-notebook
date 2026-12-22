"""Execution service for R41-F23 (R37 Embedded Analytics & Executive Dashboards)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from analytics.bi.r37_embedded_analytics_executive_dashboards_adapter import (
    EmbeddedAnalyticsRepository,
    mint_embed_jwt,
)
from analytics.bi.r37_embedded_analytics_executive_dashboards_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    BiScheduleCreateRequest,
    BiScheduleListResponse,
    BiScheduleRunResponse,
    BiScheduleUpdateRequest,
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


class EmbeddedAnalyticsService:
    """Tenant-isolated embedded BI analytics & executive dashboard schedule service."""

    def __init__(
        self, repository: Optional[EmbeddedAnalyticsRepository] = None
    ) -> None:
        self.repository = repository or EmbeddedAnalyticsRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        embed_token: Optional[str] = None,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> BiScheduleRunResponse:
        p = json.loads(record.payload_json)
        return BiScheduleRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            dashboard_id=str(p.get("dashboard_id", "")),
            dashboard_title=str(p.get("dashboard_title", "")),
            schedule_cron=str(p.get("schedule_cron", "0 8 * * 1")),
            widget_ids=[str(w) for w in p.get("widget_ids", [])],
            viewer_scopes=[str(s) for s in p.get("viewer_scopes", ["bi:read"])],
            embed_ttl_seconds=int(p.get("embed_ttl_seconds", 300)),
            embed_token_jti=str(p.get("embed_token_jti", "")),
            embed_token_sha256=str(p.get("embed_token_sha256", "")),
            embed_token=embed_token,
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_schedule(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: BiScheduleCreateRequest,
    ) -> tuple[BiScheduleRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier BI schedule."
                )
            return (
                self._to_response(
                    existing,
                    embed_token=None,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        embed_token, embed_token_jti, embed_token_sha256 = mint_embed_jwt(
            tenant_id,
            request.dashboard_id,
            request.viewer_scopes,
            request.embed_ttl_seconds,
        )
        run_id = f"r37-{uuid.uuid4().hex[:16]}"
        status = "active"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "dashboard_id": request.dashboard_id,
            "dashboard_title": request.dashboard_title,
            "schedule_cron": request.schedule_cron,
            "widget_ids": list(request.widget_ids),
            "viewer_scopes": list(request.viewer_scopes),
            "embed_ttl_seconds": request.embed_ttl_seconds,
            "embed_token_jti": embed_token_jti,
            "embed_token_sha256": embed_token_sha256,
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
            units=max(1, len(request.widget_ids)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                saved,
                embed_token=embed_token,
                replayed=False,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            ),
            False,
        )

    async def get_schedule(
        self, *, tenant_id: str, run_id: str
    ) -> BiScheduleRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"BI schedule '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_schedules(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> BiScheduleListResponse:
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
        return BiScheduleListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_schedule(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: BiScheduleUpdateRequest,
    ) -> BiScheduleRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"BI schedule '{run_id}' not found.")
        p = json.loads(existing.payload_json)
        if request.schedule_cron is not None:
            p["schedule_cron"] = request.schedule_cron
        if request.embed_ttl_seconds is not None:
            p["embed_ttl_seconds"] = request.embed_ttl_seconds

        rotated_token: Optional[str] = None
        if request.rotate_embed_token:
            dashboard_id = str(p.get("dashboard_id", ""))
            scopes = [str(s) for s in p.get("viewer_scopes", ["bi:read"])]
            ttl_seconds = int(p.get("embed_ttl_seconds", 300))
            rotated_token, new_jti, new_sha256 = mint_embed_jwt(
                tenant_id, dashboard_id, scopes, ttl_seconds
            )
            p["embed_token_jti"] = new_jti
            p["embed_token_sha256"] = new_sha256

        next_status: str = request.status_override or existing.status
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
            updated,
            embed_token=rotated_token,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
        )

    async def delete_schedule(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_schedule(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "bi.schedule_registered",
                {
                    "dashboard_id": run.dashboard_id,
                    "schedule_cron": run.schedule_cron,
                    "widget_count": len(run.widget_ids),
                },
            ),
            (
                "bi.embed_token_minted",
                {
                    "embed_token_jti": run.embed_token_jti,
                    "embed_ttl_seconds": run.embed_ttl_seconds,
                    "viewer_scopes": run.viewer_scopes,
                },
            ),
            (
                "bi.dashboard_sealed",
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


_DEFAULT_SERVICE: Optional[EmbeddedAnalyticsService] = None


def get_embedded_analytics_service() -> EmbeddedAnalyticsService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = EmbeddedAnalyticsService()
    return _DEFAULT_SERVICE


def reset_embedded_analytics_service() -> None:
    global _DEFAULT_SERVICE
    _DEFAULT_SERVICE = None
