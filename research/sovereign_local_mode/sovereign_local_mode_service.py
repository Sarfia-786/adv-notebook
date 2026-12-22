"""Service orchestration for R41-F68: Sovereign Air-Gapped & Open-Weight Local Mode (R38)."""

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
from research.sovereign_local_mode.sovereign_local_mode_adapter import (
    SovereignLocalModeRepository,
    audit_sovereign_airgap_policy,
)
from research.sovereign_local_mode.sovereign_local_mode_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    SovereignAuditRequest,
    SovereignAuditResponse,
    SovereignLocalCreateRequest,
    SovereignLocalListResponse,
    SovereignLocalRunResponse,
    SovereignLocalUpdateRequest,
)


class SovereignLocalModeService:
    """Orchestrates CRUD, sovereign air-gap auditing, SSE streaming, and health for R41-F68."""

    def __init__(
        self, repository: Optional[SovereignLocalModeRepository] = None
    ) -> None:
        self.repository = repository or SovereignLocalModeRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> SovereignLocalRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return SovereignLocalRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            title=str(data.get("title", "")),
            model_name=str(data.get("model_name", "")),
            weight_license=str(data.get("weight_license", "")),
            license_approved=bool(data.get("license_approved", False)),
            airgap_compliant=bool(data.get("airgap_compliant", False)),
            blocked_egress_endpoints=list(data.get("blocked_egress_endpoints", [])),
            context_tokens=int(data.get("context_tokens", 32768)),
            graphrag_chunking_required=bool(
                data.get("graphrag_chunking_required", True)
            ),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_run(
        self,
        *,
        tenant_id: str,
        request: SovereignLocalCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> SovereignLocalRunResponse:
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

        run_id = f"slm-{uuid.uuid4().hex[:12]}"
        audit = audit_sovereign_airgap_policy(
            run_id=run_id,
            tenant_id=tenant_id,
            model_name=request.model_name,
            weight_license=request.weight_license,
            configured_endpoints=request.configured_endpoints,
            context_tokens=request.context_tokens,
        )
        payload = {
            "title": request.title,
            "model_name": request.model_name,
            "weight_license": request.weight_license,
            "license_approved": audit["license_approved"],
            "airgap_compliant": audit["airgap_compliant"],
            "blocked_egress_endpoints": audit["blocked_egress_endpoints"],
            "context_tokens": request.context_tokens,
            "graphrag_chunking_required": audit["graphrag_chunking_required"],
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
            audit_checksum=audit["policy_sha256"],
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
        self.spans.emit("r41_f68.create_run", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_runs(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> SovereignLocalListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return SovereignLocalListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_run(
        self, *, tenant_id: str, run_id: str
    ) -> SovereignLocalRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Sovereign local mode run '{run_id}' not found.")
        return self._to_response(rec)

    async def update_run(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: SovereignLocalUpdateRequest,
    ) -> SovereignLocalRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Sovereign local mode run '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.title is not None:
            payload["title"] = request.title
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

    async def delete_run(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Sovereign local mode run '{run_id}' not found.")
        return True

    async def audit_policy(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: SovereignAuditRequest,
    ) -> SovereignAuditResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Sovereign local mode run '{run_id}' not found.")
        result = audit_sovereign_airgap_policy(
            run_id=run_id,
            tenant_id=tenant_id,
            model_name=request.model_name,
            weight_license=request.weight_license,
            configured_endpoints=request.configured_endpoints,
            context_tokens=request.context_tokens,
        )
        return SovereignAuditResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Sovereign local mode run '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.sovereign_local_mode.audited",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[SovereignLocalModeService] = None


def get_sovereign_local_mode_service() -> SovereignLocalModeService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = SovereignLocalModeService()
    return _service_singleton
