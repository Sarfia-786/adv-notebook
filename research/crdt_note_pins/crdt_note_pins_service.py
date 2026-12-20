"""Service orchestration for R41-F63: R11 Multiplayer CRDT Research Notebook & Note Pins."""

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
from research.crdt_note_pins.crdt_note_pins_adapter import (
    CrdtNotePinsRepository,
    merge_crdt_note_pins,
)
from research.crdt_note_pins.crdt_note_pins_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    CrdtNoteCreateRequest,
    CrdtNoteListResponse,
    CrdtNoteOp,
    CrdtNoteRunResponse,
    CrdtNoteSyncRequest,
    CrdtNoteSyncResponse,
    CrdtNoteUpdateRequest,
)


class CrdtNotePinsService:
    """Orchestrates CRUD, CRDT note-pin syncing, SSE streaming, and health for R41-F63."""

    def __init__(self, repository: Optional[CrdtNotePinsRepository] = None) -> None:
        self.repository = repository or CrdtNotePinsRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> CrdtNoteRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return CrdtNoteRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            notebook_id=str(data.get("notebook_id", "nb-default")),
            title=str(data.get("title", "")),
            merged_notes=dict(data.get("merged_notes", {})),
            pinned_note_ids=list(data.get("pinned_note_ids", [])),
            actor_attributions=list(data.get("actor_attributions", [])),
            vector_clock=dict(data.get("vector_clock", {})),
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
        request: CrdtNoteCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> CrdtNoteRunResponse:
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

        run_id = f"crdt-{uuid.uuid4().hex[:12]}"
        merged = merge_crdt_note_pins(
            run_id=run_id,
            tenant_id=tenant_id,
            local_ops=request.initial_ops,
            remote_ops=[],
        )
        payload = {
            "notebook_id": request.notebook_id,
            "title": request.title,
            "merged_notes": merged["merged_notes"],
            "pinned_note_ids": merged["pinned_note_ids"],
            "actor_attributions": merged["actor_attributions"],
            "vector_clock": merged["vector_clock"],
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
            audit_checksum=merged["snapshot_sha256"],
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
        self.spans.emit("r41_f63.create_run", {"tenant_id": tenant_id}, dt)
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
    ) -> CrdtNoteListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return CrdtNoteListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_run(self, *, tenant_id: str, run_id: str) -> CrdtNoteRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"CRDT note pins run '{run_id}' not found.")
        return self._to_response(rec)

    async def update_run(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: CrdtNoteUpdateRequest,
    ) -> CrdtNoteRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"CRDT note pins run '{run_id}' not found.")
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
            raise NotFoundError(f"CRDT note pins run '{run_id}' not found.")
        return True

    async def sync_notes(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: CrdtNoteSyncRequest,
    ) -> CrdtNoteSyncResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"CRDT note pins run '{run_id}' not found.")
        data: dict[str, Any] = json.loads(existing.payload_json or "{}")
        existing_ops = [
            CrdtNoteOp.model_validate(raw)
            for raw in dict(data.get("merged_notes", {})).values()
        ]
        result = merge_crdt_note_pins(
            run_id=run_id,
            tenant_id=tenant_id,
            local_ops=[*existing_ops, *request.local_ops],
            remote_ops=request.remote_ops,
        )
        return CrdtNoteSyncResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"CRDT note pins run '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.crdt_note_pins.synced",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[CrdtNotePinsService] = None


def get_crdt_note_pins_service() -> CrdtNotePinsService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = CrdtNotePinsService()
    return _service_singleton
