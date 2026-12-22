"""Service orchestration for R41-F80: Final Master Launch Readiness, Verification & GTM Gate."""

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
from research.final_launch_readiness.final_launch_readiness_adapter import (
    FinalLaunchReadinessRepository,
    evaluate_final_launch_readiness,
)
from research.final_launch_readiness.final_launch_readiness_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    LaunchReadinessCreateRequest,
    LaunchReadinessEvaluateRequest,
    LaunchReadinessEvaluateResponse,
    LaunchReadinessListResponse,
    LaunchReadinessRunResponse,
    LaunchReadinessUpdateRequest,
)


class FinalLaunchReadinessService:
    """Orchestrates CRUD, launch gate evaluation, SSE streaming, and health for R41-F80."""

    def __init__(
        self, repository: Optional[FinalLaunchReadinessRepository] = None
    ) -> None:
        self.repository = repository or FinalLaunchReadinessRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> LaunchReadinessRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return LaunchReadinessRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            release_version=str(data.get("release_version", "")),
            completed_feature_count=int(data.get("completed_feature_count", 0)),
            completion_pct=float(data.get("completion_pct", 0.0)),
            failed_critical_gates=list(data.get("failed_critical_gates", [])),
            launch_approved=bool(data.get("launch_approved", False)),
            gate_count=int(data.get("gate_count", 0)),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_readiness_run(
        self,
        *,
        tenant_id: str,
        request: LaunchReadinessCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> LaunchReadinessRunResponse:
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

        run_id = f"lrg-{uuid.uuid4().hex[:12]}"
        evaluated = evaluate_final_launch_readiness(
            run_id=run_id,
            tenant_id=tenant_id,
            release_version=request.release_version,
            completed_feature_count=request.completed_feature_count,
            gates=request.gates,
        )
        payload = {
            "release_version": request.release_version,
            "completed_feature_count": request.completed_feature_count,
            "completion_pct": evaluated["completion_pct"],
            "failed_critical_gates": evaluated["failed_critical_gates"],
            "launch_approved": evaluated["launch_approved"],
            "gate_count": len(request.gates),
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
            audit_checksum=evaluated["readiness_sha256"],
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
        self.spans.emit("r41_f80.create_readiness_run", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_readiness_runs(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> LaunchReadinessListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return LaunchReadinessListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_readiness_run(
        self, *, tenant_id: str, run_id: str
    ) -> LaunchReadinessRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Final launch readiness run '{run_id}' not found.")
        return self._to_response(rec)

    async def update_readiness_run(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: LaunchReadinessUpdateRequest,
    ) -> LaunchReadinessRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Final launch readiness run '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.release_version is not None:
            payload["release_version"] = request.release_version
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

    async def delete_readiness_run(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Final launch readiness run '{run_id}' not found.")
        return True

    async def evaluate_readiness(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: LaunchReadinessEvaluateRequest,
    ) -> LaunchReadinessEvaluateResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Final launch readiness run '{run_id}' not found.")
        result = evaluate_final_launch_readiness(
            run_id=run_id,
            tenant_id=tenant_id,
            release_version=request.release_version,
            completed_feature_count=request.completed_feature_count,
            gates=request.gates,
        )
        return LaunchReadinessEvaluateResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Final launch readiness run '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.final_launch_readiness.evaluated",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[FinalLaunchReadinessService] = None


def get_final_launch_readiness_service() -> FinalLaunchReadinessService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = FinalLaunchReadinessService()
    return _service_singleton
