"""Service orchestration for R41-F77: Native Offline Desktop Studio (Tauri + Local Models)."""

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
from research.offline_desktop_studio.offline_desktop_studio_adapter import (
    OfflineDesktopStudioRepository,
    reconcile_crdt_delta_sync,
)
from research.offline_desktop_studio.offline_desktop_studio_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    OfflineDesktopCreateRequest,
    OfflineDesktopListResponse,
    OfflineDesktopRunResponse,
    OfflineDesktopUpdateRequest,
    OfflineSyncRequest,
    OfflineSyncResponse,
)


class OfflineDesktopStudioService:
    """Orchestrates CRUD, CRDT vault sync, SSE streaming, and health for R41-F77."""

    def __init__(
        self, repository: Optional[OfflineDesktopStudioRepository] = None
    ) -> None:
        self.repository = repository or OfflineDesktopStudioRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> OfflineDesktopRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return OfflineDesktopRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            vault_name=str(data.get("vault_name", "")),
            local_model=str(data.get("local_model", "llama-3.2-3b-q4")),
            vault_boot_ms=float(data.get("vault_boot_ms", 0.0)),
            boot_sla_met=bool(data.get("boot_sla_met", True)),
            merged_doc_count=int(data.get("merged_doc_count", 0)),
            conflicts_resolved=int(data.get("conflicts_resolved", 0)),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_studio(
        self,
        *,
        tenant_id: str,
        request: OfflineDesktopCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> OfflineDesktopRunResponse:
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

        run_id = f"ods-{uuid.uuid4().hex[:12]}"
        synced = reconcile_crdt_delta_sync(
            run_id=run_id,
            tenant_id=tenant_id,
            local_ops=request.local_ops,
            remote_ops=request.remote_ops,
            vault_boot_ms=request.vault_boot_ms,
        )
        payload = {
            "vault_name": request.vault_name,
            "local_model": request.local_model,
            "vault_boot_ms": request.vault_boot_ms,
            "boot_sla_met": synced["boot_sla_met"],
            "merged_doc_count": len(synced["merged_doc_states"]),
            "conflicts_resolved": synced["conflicts_resolved"],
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
            audit_checksum=synced["sync_sha256"],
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
        self.spans.emit("r41_f77.create_studio", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_studios(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> OfflineDesktopListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return OfflineDesktopListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_studio(
        self, *, tenant_id: str, run_id: str
    ) -> OfflineDesktopRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Offline desktop studio '{run_id}' not found.")
        return self._to_response(rec)

    async def update_studio(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: OfflineDesktopUpdateRequest,
    ) -> OfflineDesktopRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Offline desktop studio '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.vault_name is not None:
            payload["vault_name"] = request.vault_name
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

    async def delete_studio(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Offline desktop studio '{run_id}' not found.")
        return True

    async def sync_vault(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: OfflineSyncRequest,
    ) -> OfflineSyncResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Offline desktop studio '{run_id}' not found.")
        result = reconcile_crdt_delta_sync(
            run_id=run_id,
            tenant_id=tenant_id,
            local_ops=request.local_ops,
            remote_ops=request.remote_ops,
            vault_boot_ms=request.vault_boot_ms,
        )
        return OfflineSyncResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Offline desktop studio '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.offline_desktop_studio.synced",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[OfflineDesktopStudioService] = None


def get_offline_desktop_studio_service() -> OfflineDesktopStudioService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = OfflineDesktopStudioService()
    return _service_singleton
