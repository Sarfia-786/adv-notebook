"""Service orchestration for R41-F71: SurrealDB-to-Postgres/pgvector Unified Storage Option."""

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
from research.pgvector_unified_storage.pgvector_unified_storage_adapter import (
    PgvectorUnifiedStorageRepository,
    compile_pg17_pgvector_migration_plan,
)
from research.pgvector_unified_storage.pgvector_unified_storage_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    PgStorageCreateRequest,
    PgStorageListResponse,
    PgStoragePlanRequest,
    PgStoragePlanResponse,
    PgStorageRunResponse,
    PgStorageUpdateRequest,
)


class PgvectorUnifiedStorageService:
    """Orchestrates CRUD, PG17/pgvector DDL/RLS planning, SSE, and health for R41-F71."""

    def __init__(
        self, repository: Optional[PgvectorUnifiedStorageRepository] = None
    ) -> None:
        self.repository = repository or PgvectorUnifiedStorageRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> PgStorageRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return PgStorageRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            target_schema=str(data.get("target_schema", "adv_notebook")),
            table_name=str(data.get("table_name", "")),
            embedding_dims=int(data.get("embedding_dims", 1536)),
            rls_enforced=bool(data.get("rls_enforced", True)),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_plan(
        self,
        *,
        tenant_id: str,
        request: PgStorageCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> PgStorageRunResponse:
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

        run_id = f"pgv-{uuid.uuid4().hex[:12]}"
        compiled = compile_pg17_pgvector_migration_plan(
            run_id=run_id,
            tenant_id=tenant_id,
            target_schema=request.target_schema,
            table_name=request.table_name,
            embedding_dims=request.embedding_dims,
            enable_rls=request.enable_rls,
            hnsw_m=request.hnsw_m,
        )
        payload = {
            "target_schema": request.target_schema,
            "table_name": request.table_name,
            "embedding_dims": request.embedding_dims,
            "rls_enforced": compiled["rls_enforced"],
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
            audit_checksum=compiled["plan_sha256"],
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
        self.spans.emit("r41_f71.create_plan", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_plans(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> PgStorageListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return PgStorageListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_plan(self, *, tenant_id: str, run_id: str) -> PgStorageRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"PG storage plan '{run_id}' not found.")
        return self._to_response(rec)

    async def update_plan(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PgStorageUpdateRequest,
    ) -> PgStorageRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"PG storage plan '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.enable_rls is not None:
            payload["rls_enforced"] = request.enable_rls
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

    async def delete_plan(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"PG storage plan '{run_id}' not found.")
        return True

    async def compile_plan(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PgStoragePlanRequest,
    ) -> PgStoragePlanResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"PG storage plan '{run_id}' not found.")
        result = compile_pg17_pgvector_migration_plan(
            run_id=run_id,
            tenant_id=tenant_id,
            target_schema=request.target_schema,
            table_name=request.table_name,
            embedding_dims=request.embedding_dims,
            enable_rls=request.enable_rls,
            hnsw_m=request.hnsw_m,
            include_recursive_cte_graph=request.include_recursive_cte_graph,
        )
        return PgStoragePlanResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"PG storage plan '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.pgvector_storage.planned",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[PgvectorUnifiedStorageService] = None


def get_pgvector_unified_storage_service() -> PgvectorUnifiedStorageService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = PgvectorUnifiedStorageService()
    return _service_singleton
