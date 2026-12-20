"""Service orchestration for R41-F57: Source-Change Diff Alerts & Automated Brief Re-Synthesis."""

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
from open_notebook.exceptions import ConflictError, NotFoundError
from research.source_diff_alerts.source_diff_alerts_adapter import (
    SourceDiffAlertsRepository,
    evaluate_source_change_diff,
)
from research.source_diff_alerts.source_diff_alerts_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    SourceDiffActionRequest,
    SourceDiffActionResponse,
    SourceDiffCreateRequest,
    SourceDiffListResponse,
    SourceDiffRunResponse,
    SourceDiffUpdateRequest,
)


class SourceDiffAlertsService:
    """Orchestrates CRUD, diff alerting, SSE streaming, and health for R41-F57."""

    def __init__(self, repository: Optional[SourceDiffAlertsRepository] = None) -> None:
        self.repository = repository or SourceDiffAlertsRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> SourceDiffRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return SourceDiffRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            source_id=str(data.get("source_id", "")),
            brief_id=str(data.get("brief_id", "")),
            baseline_sha256=str(data.get("baseline_sha256", "")),
            updated_sha256=str(data.get("updated_sha256", "")),
            semantic_change_ratio=float(data.get("semantic_change_ratio", 0.0)),
            alert_triggered=bool(data.get("alert_triggered", False)),
            resynthesis_required=bool(data.get("resynthesis_required", False)),
            alert_channel=str(data.get("alert_channel", "r25_email_ws")),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_diff_alert(
        self,
        *,
        tenant_id: str,
        request: SourceDiffCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> SourceDiffRunResponse:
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

        run_id = f"diff-{uuid.uuid4().hex[:12]}"
        diff_res = evaluate_source_change_diff(
            run_id=run_id,
            tenant_id=tenant_id,
            baseline_text=request.baseline_text,
            updated_text=request.updated_text,
            semantic_threshold=request.semantic_threshold,
        )
        payload = {
            "source_id": request.source_id,
            "brief_id": request.brief_id,
            "baseline_sha256": diff_res["baseline_sha256"],
            "updated_sha256": diff_res["updated_sha256"],
            "semantic_change_ratio": diff_res["semantic_change_ratio"],
            "alert_triggered": diff_res["alert_triggered"],
            "resynthesis_required": diff_res["resynthesis_required"],
            "alert_channel": request.alert_channel,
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
            audit_checksum=diff_res["diff_sha256"],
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
        self.spans.emit("r41_f57.create_diff_alert", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_diff_alerts(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> SourceDiffListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return SourceDiffListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_diff_alert(
        self, *, tenant_id: str, run_id: str
    ) -> SourceDiffRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Source diff alert '{run_id}' not found.")
        return self._to_response(rec)

    async def update_diff_alert(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: SourceDiffUpdateRequest,
    ) -> SourceDiffRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Source diff alert '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.semantic_threshold is not None:
            ratio = float(payload.get("semantic_change_ratio", 0.0))
            triggered = ratio >= request.semantic_threshold
            payload["alert_triggered"] = triggered
            payload["resynthesis_required"] = triggered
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

    async def delete_diff_alert(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Source diff alert '{run_id}' not found.")
        return True

    async def evaluate_diff(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: SourceDiffActionRequest,
    ) -> SourceDiffActionResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Source diff alert '{run_id}' not found.")
        result = evaluate_source_change_diff(
            run_id=run_id,
            tenant_id=tenant_id,
            baseline_text=request.baseline_text,
            updated_text=request.updated_text,
            semantic_threshold=request.semantic_threshold,
            brief_sections=request.brief_sections,
        )
        return SourceDiffActionResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Source diff alert '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.source_diff.evaluated",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[SourceDiffAlertsService] = None


def get_source_diff_alerts_service() -> SourceDiffAlertsService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = SourceDiffAlertsService()
    return _service_singleton
