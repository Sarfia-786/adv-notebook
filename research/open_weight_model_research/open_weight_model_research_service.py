"""Service orchestration for R41-F79: Open-Weight AI Model Research Matrix."""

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
from research.open_weight_model_research.open_weight_model_research_adapter import (
    OpenWeightModelResearchRepository,
    select_commercial_safe_model_combo,
)
from research.open_weight_model_research.open_weight_model_research_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    OpenWeightModelCreateRequest,
    OpenWeightModelListResponse,
    OpenWeightModelRunResponse,
    OpenWeightModelUpdateRequest,
    OpenWeightSelectRequest,
    OpenWeightSelectResponse,
)


class OpenWeightModelResearchService:
    """Orchestrates CRUD, commercial-safe model selection, SSE streaming, and health for R41-F79."""

    def __init__(
        self, repository: Optional[OpenWeightModelResearchRepository] = None
    ) -> None:
        self.repository = repository or OpenWeightModelResearchRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> OpenWeightModelRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return OpenWeightModelRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            profile_name=str(data.get("profile_name", "")),
            deployment_tier=str(data.get("deployment_tier", "balanced")),
            approved_count=int(data.get("approved_count", 0)),
            quarantined_count=int(data.get("quarantined_count", 0)),
            vram_fits=bool(data.get("vram_fits", True)),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_profile(
        self,
        *,
        tenant_id: str,
        request: OpenWeightModelCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> OpenWeightModelRunResponse:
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

        run_id = f"owm-{uuid.uuid4().hex[:12]}"
        selected = select_commercial_safe_model_combo(
            run_id=run_id,
            tenant_id=tenant_id,
            deployment_tier=request.deployment_tier,
            gpu_vram_gb=request.gpu_vram_gb,
            candidate_models=request.candidate_models,
        )
        payload = {
            "profile_name": request.profile_name,
            "deployment_tier": request.deployment_tier,
            "approved_count": len(selected["approved_models"]),
            "quarantined_count": len(selected["quarantined_models"]),
            "vram_fits": selected["vram_fits"],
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
            audit_checksum=selected["matrix_sha256"],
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
        self.spans.emit("r41_f79.create_profile", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_profiles(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> OpenWeightModelListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return OpenWeightModelListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_profile(
        self, *, tenant_id: str, run_id: str
    ) -> OpenWeightModelRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Open-weight model profile '{run_id}' not found.")
        return self._to_response(rec)

    async def update_profile(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: OpenWeightModelUpdateRequest,
    ) -> OpenWeightModelRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Open-weight model profile '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=next_status,
            payload_json=existing.payload_json,
            audit_checksum=existing.audit_checksum,
        )
        return self._to_response(updated)

    async def delete_profile(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Open-weight model profile '{run_id}' not found.")
        return True

    async def select_combo(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: OpenWeightSelectRequest,
    ) -> OpenWeightSelectResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Open-weight model profile '{run_id}' not found.")
        result = select_commercial_safe_model_combo(
            run_id=run_id,
            tenant_id=tenant_id,
            deployment_tier=request.deployment_tier,
            gpu_vram_gb=request.gpu_vram_gb,
            candidate_models=request.candidate_models,
        )
        return OpenWeightSelectResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Open-weight model profile '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.open_weight_models.selected",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[OpenWeightModelResearchService] = None


def get_open_weight_model_research_service() -> OpenWeightModelResearchService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = OpenWeightModelResearchService()
    return _service_singleton
