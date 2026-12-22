"""Service orchestration for R41-F78: Zotero, Readwise, Obsidian & NotebookLM One-Click Migrator."""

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
from research.library_migrator.library_migrator_adapter import (
    LibraryMigratorRepository,
    migrate_external_library_items,
)
from research.library_migrator.library_migrator_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    LibraryMigrateRequest,
    LibraryMigrateResponse,
    LibraryMigratorCreateRequest,
    LibraryMigratorListResponse,
    LibraryMigratorRunResponse,
    LibraryMigratorUpdateRequest,
)


class LibraryMigratorService:
    """Orchestrates CRUD, external library migration, SSE streaming, and health for R41-F78."""

    def __init__(self, repository: Optional[LibraryMigratorRepository] = None) -> None:
        self.repository = repository or LibraryMigratorRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> LibraryMigratorRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return LibraryMigratorRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            title=str(data.get("title", "")),
            source_platform=str(data.get("source_platform", "zotero")),
            imported_count=int(data.get("imported_count", 0)),
            skipped_corrupt_ids=list(data.get("skipped_corrupt_ids", [])),
            preserved_tags=list(data.get("preserved_tags", [])),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_migration(
        self,
        *,
        tenant_id: str,
        request: LibraryMigratorCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> LibraryMigratorRunResponse:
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

        run_id = f"mig-{uuid.uuid4().hex[:12]}"
        migrated = migrate_external_library_items(
            run_id=run_id,
            tenant_id=tenant_id,
            source_platform=request.source_platform,
            items=request.items,
        )
        payload = {
            "title": request.title,
            "source_platform": request.source_platform,
            "imported_count": migrated["imported_count"],
            "skipped_corrupt_ids": migrated["skipped_corrupt_ids"],
            "preserved_tags": migrated["preserved_tags"],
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
            audit_checksum=migrated["migration_sha256"],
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
        self.spans.emit("r41_f78.create_migration", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_migrations(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> LibraryMigratorListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return LibraryMigratorListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_migration(
        self, *, tenant_id: str, run_id: str
    ) -> LibraryMigratorRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Library migration '{run_id}' not found.")
        return self._to_response(rec)

    async def update_migration(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: LibraryMigratorUpdateRequest,
    ) -> LibraryMigratorRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Library migration '{run_id}' not found.")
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

    async def delete_migration(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Library migration '{run_id}' not found.")
        return True

    async def migrate_library(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: LibraryMigrateRequest,
    ) -> LibraryMigrateResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Library migration '{run_id}' not found.")
        result = migrate_external_library_items(
            run_id=run_id,
            tenant_id=tenant_id,
            source_platform=request.source_platform,
            items=request.items,
        )
        return LibraryMigrateResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Library migration '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.library_migrator.migrated",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[LibraryMigratorService] = None


def get_library_migrator_service() -> LibraryMigratorService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = LibraryMigratorService()
    return _service_singleton
