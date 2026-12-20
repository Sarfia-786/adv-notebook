"""Execution service for R41-F06 (R11 CRDT Multiplayer Research Notes)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator, Sequence
from typing import Any, Optional

from api.auth_guard import ProdAuthError
from core.prod_kernel import (
    GENESIS_CHECKSUM,
    SCHEMA_VERSION,
    CloudEventEnvelope,
    PersistedFeatureRecord,
    canonical_json,
    compute_audit_checksum,
    sha256_hex,
    utc_now_iso,
)
from core.r11.r11_crdt_multiplayer_research_notes_adapter import (
    CrdtNotesRepository,
    merge_and_rank_crdt_blocks,
)
from core.r11.r11_crdt_multiplayer_research_notes_schema import (
    CANONICAL_ROUTE,
    EVENT_TYPE,
    FEATURE_ID,
    CrdtNotesCreateRequest,
    CrdtNotesListResponse,
    CrdtNotesRunResponse,
    CrdtNotesUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


def _resolve_effective_acl_bitmaps(
    requested_bitmaps: list[str],
    *,
    tenant_id: str,
    actor_id: Optional[str] = None,
    actor_roles: Sequence[str] = (),
) -> list[str]:
    """Intersect client-supplied ACL bitmaps with server-derived principal scope.

    Rejects wildcard ``*`` for non-admin callers with HTTP 403 ``ProdAuthError``.
    Preserves valid same-tenant/workspace bitmap IDs for admin and editor roles
    while blocking cross-tenant ``tenant:*`` namespace claims.
    """
    roles_lower = {r.strip().lower() for r in actor_roles if r and r.strip()}
    is_admin = "admin" in roles_lower
    is_editor = "editor" in roles_lower

    server_scope: set[str] = {f"tenant:{tenant_id}"}
    if actor_id:
        server_scope.add(f"actor:{actor_id}")
    for role in roles_lower:
        server_scope.add(f"role:{role}")

    effective: list[str] = []
    for raw in requested_bitmaps:
        bm = raw.strip()
        if not bm:
            continue
        if bm == "*":
            if not is_admin:
                raise ProdAuthError(
                    status_code=403,
                    code="FORBIDDEN_ACL_WILDCARD",
                    detail="Wildcard ACL bitmap '*' is forbidden for non-admin callers.",
                )
            effective.append(bm)
            continue
        if bm in server_scope:
            effective.append(bm)
            continue
        if bm.startswith("tenant:") and bm != f"tenant:{tenant_id}":
            continue
        if (
            bm.startswith("actor:")
            and actor_id
            and bm != f"actor:{actor_id}"
            and not is_admin
        ):
            continue
        if bm.startswith("role:") and bm not in server_scope and not is_admin:
            continue
        if is_admin or is_editor:
            effective.append(bm)

    return list(dict.fromkeys(effective)) if effective else sorted(server_scope)


class CrdtNotesService:
    """Tenant-isolated CRDT multiplayer research notes & RRF query service."""

    def __init__(self, repository: Optional[CrdtNotesRepository] = None) -> None:
        self.repository = repository or CrdtNotesRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> CrdtNotesRunResponse:
        payload = json.loads(record.payload_json)
        return CrdtNotesRunResponse(
            schema_version=SCHEMA_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            notebook_id=str(payload.get("notebook_id", "")),
            query=str(payload.get("query", "")),
            lamport_clock=int(payload.get("lamport_clock", 0)),
            merged_block_count=int(payload.get("merged_block_count", 0)),
            filtered_out_acl_count=int(payload.get("filtered_out_acl_count", 0)),
            ranked_blocks=list(payload.get("ranked_blocks", [])),
            crdt_state_digest=str(payload.get("crdt_state_digest", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_note_run(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: CrdtNotesCreateRequest,
        actor_id: Optional[str] = None,
        actor_roles: Sequence[str] = ("editor",),
    ) -> tuple[CrdtNotesRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        effective_bitmaps = _resolve_effective_acl_bitmaps(
            request.allowed_acl_bitmaps,
            tenant_id=tenant_id,
            actor_id=actor_id,
            actor_roles=actor_roles,
        )

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier CRDT notes payload."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        merged_map, ranked, lamport, filtered_out, digest = merge_and_rank_crdt_blocks(
            existing_blocks={},
            incoming_ops=request.operations,
            allowed_acl_bitmaps=effective_bitmaps,
            rrf_k=request.rrf_k,
        )
        run_id = f"r11-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "notebook_id": request.notebook_id,
            "query": request.query,
            "allowed_acl_bitmaps": effective_bitmaps,
            "rrf_k": request.rrf_k,
            "merged_blocks": merged_map,
            "ranked_blocks": ranked,
            "lamport_clock": lamport,
            "merged_block_count": len(merged_map),
            "filtered_out_acl_count": filtered_out,
            "crdt_state_digest": digest,
            "metadata": request.metadata,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="completed",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="completed",
            payload_json=payload_json,
            audit_checksum=checksum,
            version=1,
            created_at=now,
            updated_at=now,
        )
        saved = await self.repository.create(record)
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=saved.id,
            units=max(1, len(request.operations)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                saved, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def get_note_run(
        self, *, tenant_id: str, run_id: str
    ) -> CrdtNotesRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"CRDT notes run '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_note_runs(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> CrdtNotesListResponse:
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
        return CrdtNotesListResponse(
            schema_version=SCHEMA_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_note_run(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: CrdtNotesUpdateRequest,
    ) -> CrdtNotesRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"CRDT notes run '{run_id}' not found.")
        payload = json.loads(existing.payload_json)
        merged_map, ranked, lamport, filtered_out, digest = merge_and_rank_crdt_blocks(
            existing_blocks=dict(payload.get("merged_blocks", {})),
            incoming_ops=request.operations,
            allowed_acl_bitmaps=list(payload.get("allowed_acl_bitmaps", ["default"])),
            rrf_k=int(payload.get("rrf_k", 60)),
        )
        payload["merged_blocks"] = merged_map
        payload["ranked_blocks"] = ranked
        payload["lamport_clock"] = lamport
        payload["merged_block_count"] = len(merged_map)
        payload["filtered_out_acl_count"] = filtered_out
        payload["crdt_state_digest"] = digest
        next_status = request.status_override or existing.status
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

    async def delete_note_run(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": SCHEMA_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_note_run(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "crdt.merged",
                {
                    "lamport_clock": run.lamport_clock,
                    "merged_block_count": run.merged_block_count,
                },
            ),
            (
                "rrf.ranked",
                {
                    "filtered_out_acl_count": run.filtered_out_acl_count,
                    "crdt_state_digest": run.crdt_state_digest,
                },
            ),
            (
                "notes.synced",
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
            "schema_version": SCHEMA_VERSION,
            "status": "degraded" if degraded else "healthy",
            "circuit_state": breaker.state.value,
            "failure_count": breaker.failure_count,
            "otel_buffered_spans": self.repository.otel_buffer.count,
        }


_DEFAULT_SERVICE: Optional[CrdtNotesService] = None


def get_crdt_notes_service() -> CrdtNotesService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = CrdtNotesService()
    return _DEFAULT_SERVICE
