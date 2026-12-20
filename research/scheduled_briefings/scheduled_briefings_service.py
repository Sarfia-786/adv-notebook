"""Service orchestration for R41-F74: Scheduled Autonomous Research Briefings via R03."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, AsyncIterator, Optional

from core.prod_kernel import (
    CloudEventEnvelope,
    OtelSpanRingBuffer,
    PersistedFeatureRecord,
    sha256_hex,
    utc_now_iso,
    validate_status_transition,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError
from research.scheduled_briefings.scheduled_briefings_adapter import (
    ScheduledBriefingsRepository,
    evaluate_scheduled_briefing_dispatch,
)
from research.scheduled_briefings.scheduled_briefings_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    BriefingDispatchRequest,
    BriefingDispatchResponse,
    ScheduledBriefingCreateRequest,
    ScheduledBriefingListResponse,
    ScheduledBriefingRunResponse,
    ScheduledBriefingUpdateRequest,
)


class ScheduledBriefingsService:
    """Orchestrates CRUD, dispatch evaluation, SSE streaming, and health for R41-F74."""

    def __init__(
        self, repository: Optional[ScheduledBriefingsRepository] = None
    ) -> None:
        self.repository = repository or ScheduledBriefingsRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> ScheduledBriefingRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return ScheduledBriefingRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            title=str(data.get("title", "")),
            cron_expr=str(data.get("cron_expr", "")),
            changed_sources_count=int(data.get("changed_sources_count", 0)),
            budget_approved=bool(data.get("budget_approved", False)),
            should_dispatch=bool(data.get("should_dispatch", False)),
            skip_reason=data.get("skip_reason"),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_briefing(
        self,
        *,
        tenant_id: str,
        request: ScheduledBriefingCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> ScheduledBriefingRunResponse:
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)
        idem = (idempotency_key or "").strip() or f"idem-{uuid.uuid4().hex}"
        fp = sha256_hex(json.dumps(request.model_dump(mode="json"), sort_keys=True))

        existing = await self.repository.get_by_idempotency_key(tenant_id, idem)
        if existing is not None:
            if existing.request_fingerprint != fp:
                raise ConflictError(
                    "Idempotency-Key already used with a different payload."
                )
            dt = (time.perf_counter() - t0) * 1000.0
            return self._to_response(
                existing,
                replayed=True,
                degraded=tenant_id in self.repository.degraded_tenants,
                latency_ms=dt,
            )

        run_id = f"brf-{uuid.uuid4().hex[:12]}"
        evaluated = evaluate_scheduled_briefing_dispatch(
            run_id=run_id,
            tenant_id=tenant_id,
            cron_expr=request.cron_expr,
            previous_source_hashes=request.previous_source_hashes,
            current_source_hashes=request.current_source_hashes,
            estimated_cost_usd=request.estimated_cost_usd,
            max_budget_usd=request.max_budget_usd,
        )
        payload = {
            "title": request.title,
            "cron_expr": evaluated["cron_expr"],
            "changed_sources_count": evaluated["changed_sources_count"],
            "budget_approved": evaluated["budget_approved"],
            "should_dispatch": evaluated["should_dispatch"],
            "skip_reason": evaluated["skip_reason"],
        }
        payload_json = json.dumps(payload, sort_keys=True)
        now = utc_now_iso()
        rec = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=idem,
            request_fingerprint=fp,
            status="active",
            version=1,
            payload_json=payload_json,
            audit_checksum=evaluated["dispatch_sha256"],
            created_at=now,
            updated_at=now,
            deleted_at=None,
        )
        await self.repository.create(rec)
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=run_id,
            units=1,
            idempotency_key=idem,
        )
        dt = (time.perf_counter() - t0) * 1000.0
        self.spans.emit("r41_f74.create_briefing", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_briefings(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> ScheduledBriefingListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return ScheduledBriefingListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_briefing(
        self, *, tenant_id: str, run_id: str
    ) -> ScheduledBriefingRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Scheduled briefing '{run_id}' not found.")
        return self._to_response(rec)

    async def update_briefing(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: ScheduledBriefingUpdateRequest,
    ) -> ScheduledBriefingRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Scheduled briefing '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.title is not None:
            payload["title"] = request.title
        if request.cron_expr is not None:
            normalized_cron = " ".join(request.cron_expr.split())
            if len(normalized_cron.split()) != 5:
                raise InvalidInputError(
                    f"Invalid cron expression '{request.cron_expr}': expected exactly 5 fields."
                )
            payload["cron_expr"] = normalized_cron
        payload_json = json.dumps(payload, sort_keys=True)
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=next_status,
            payload_json=payload_json,
            audit_checksum=sha256_hex(payload_json),
        )
        return self._to_response(updated)

    async def delete_briefing(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Scheduled briefing '{run_id}' not found.")
        return True

    async def dispatch_briefing(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: BriefingDispatchRequest,
    ) -> BriefingDispatchResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Scheduled briefing '{run_id}' not found.")
        result = evaluate_scheduled_briefing_dispatch(
            run_id=run_id,
            tenant_id=tenant_id,
            cron_expr=request.cron_expr,
            previous_source_hashes=request.previous_source_hashes,
            current_source_hashes=request.current_source_hashes,
            estimated_cost_usd=request.estimated_cost_usd,
            max_budget_usd=request.max_budget_usd,
        )
        return BriefingDispatchResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Scheduled briefing '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.scheduled_briefings.evaluated",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[ScheduledBriefingsService] = None


def get_scheduled_briefings_service() -> ScheduledBriefingsService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = ScheduledBriefingsService()
    return _service_singleton
