"""Execution service for R41-F22 (R11 CRDT Multiplayer Co-Editing & Presence)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from collab.crdt.r11_crdt_multiplayer_co_editing_presence_adapter import (
    CollabCrdtRepository,
    compute_crdt_snapshot_digest,
    merge_crdt_lww_state,
    merge_state_vectors,
)
from collab.crdt.r11_crdt_multiplayer_co_editing_presence_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    CollabCrdtCreateRequest,
    CollabCrdtListResponse,
    CollabCrdtRunResponse,
    CollabCrdtUpdateRequest,
    CrdtMergeRequest,
    CrdtMergeResponse,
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


class CollabCrdtService:
    """Tenant-isolated CRDT multiplayer co-editing & presence service."""

    def __init__(self, repository: Optional[CollabCrdtRepository] = None) -> None:
        self.repository = repository or CollabCrdtRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> CollabCrdtRunResponse:
        p = json.loads(record.payload_json)
        raw_sv = p.get("merged_state_vector", {})
        sv = (
            {str(k): int(v) for k, v in raw_sv.items()}
            if isinstance(raw_sv, dict)
            else {}
        )
        return CollabCrdtRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            room_id=str(p.get("room_id", "")),
            document_id=str(p.get("document_id", "")),
            merged_state_vector=sv,
            op_count=int(p.get("op_count", 0)),
            active_peers=[str(x) for x in p.get("active_peers", [])],
            snapshot_sha256=str(p.get("snapshot_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_snapshot(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: CollabCrdtCreateRequest,
    ) -> tuple[CollabCrdtRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier CRDT snapshot."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        ops_dicts = [op.model_dump() for op in request.delta_ops]
        merged_sv = merge_state_vectors(request.state_vector, {}, ops_dicts)
        op_ids = sorted({str(op["op_id"]) for op in ops_dicts})
        peers = sorted({p.strip() for p in request.active_peers if p.strip()})
        digest = compute_crdt_snapshot_digest(
            room_id=request.room_id,
            document_id=request.document_id,
            merged_state_vector=merged_sv,
            op_ids=op_ids,
        )
        run_id = f"f22-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "room_id": request.room_id,
            "document_id": request.document_id,
            "merged_state_vector": merged_sv,
            "op_ids": op_ids,
            "op_count": len(op_ids),
            "active_peers": peers,
            "snapshot_sha256": digest,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="synced",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="synced",
            payload_json=payload_json,
            audit_checksum=checksum,
            version=1,
            deleted_at=None,
            created_at=now,
            updated_at=now,
        )
        await self.repository.create(record)
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=run_id,
            units=max(1, len(op_ids)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_snapshots(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> CollabCrdtListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return CollabCrdtListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_snapshot(
        self, *, tenant_id: str, run_id: str
    ) -> CollabCrdtRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"CRDT snapshot '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_snapshot(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: CollabCrdtUpdateRequest,
    ) -> CollabCrdtRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"CRDT snapshot '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        base_sv = {
            str(k): int(v)
            for k, v in dict(payload.get("merged_state_vector", {})).items()
        }
        new_ops = [op.model_dump() for op in request.additional_ops]
        merged_sv = merge_state_vectors(base_sv, request.incoming_state_vector, new_ops)
        op_ids = sorted(
            {str(x) for x in payload.get("op_ids", [])}
            | {str(op["op_id"]) for op in new_ops}
        )
        peers_set = {str(x) for x in payload.get("active_peers", [])}
        for p in request.add_peers:
            if p.strip():
                peers_set.add(p.strip())
        for p in request.remove_peers:
            peers_set.discard(p.strip())
        peers = sorted(peers_set)

        payload["merged_state_vector"] = merged_sv
        payload["op_ids"] = op_ids
        payload["op_count"] = len(op_ids)
        payload["active_peers"] = peers
        payload["snapshot_sha256"] = compute_crdt_snapshot_digest(
            room_id=str(payload.get("room_id", "")),
            document_id=str(payload.get("document_id", "")),
            merged_state_vector=merged_sv,
            op_ids=op_ids,
        )

        next_status: str = (
            request.status_override
            if request.status_override is not None
            else existing.status
        )
        payload_json = canonical_json(payload)
        next_checksum = compute_audit_checksum(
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
            audit_checksum=next_checksum,
        )
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def delete_snapshot(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "deleted": True,
            "id": run_id,
            "tenant_id": tenant_id,
            "usage_refunded": False,
        }

    async def merge_state(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: CrdtMergeRequest,
    ) -> CrdtMergeResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"CRDT snapshot '{run_id}' not found.")
        result = merge_crdt_lww_state(
            local_state=request.local_state,
            remote_ops=[op.model_dump() for op in request.remote_ops],
            local_vector_clock=request.local_vector_clock,
            remote_vector_clock=request.remote_vector_clock,
        )
        return CrdtMergeResponse(
            run_id=run_id,
            tenant_id=tenant_id,
            merged_state=dict(result["merged_state"]),
            merged_vector_clock=dict(result["merged_vector_clock"]),
            applied_ops=int(result["applied_ops"]),
            conflicts_resolved=int(result["conflicts_resolved"]),
            state_vector_sha256=str(result["state_vector_sha256"]),
        )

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

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"CRDT snapshot '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "crdt.merged",
                {
                    "run_id": record.id,
                    "room_id": payload.get("room_id"),
                    "op_count": payload.get("op_count"),
                },
            ),
            (
                "presence.synced",
                {
                    "run_id": record.id,
                    "active_peers": payload.get("active_peers"),
                    "snapshot_sha256": payload.get("snapshot_sha256"),
                    "audit_checksum": record.audit_checksum,
                },
            ),
        ]
        for stage, data in stages:
            envelope = CloudEventEnvelope(
                source=CANONICAL_ROUTE,
                type=EVENT_TYPE,
                subject=record.id,
                data={"stage": stage, "tenant_id": tenant_id, **data},
            )
            yield envelope.to_sse_frame()


_SERVICE_INSTANCE: Optional[CollabCrdtService] = None


def get_collab_crdt_service() -> CollabCrdtService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = CollabCrdtService()
    return _SERVICE_INSTANCE


def reset_collab_crdt_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
