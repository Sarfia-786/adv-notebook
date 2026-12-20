"""Execution service for R41-F42 (Large-File Streaming Splitter & R34 OCR Bridge)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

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
from research.large_file_ocr.large_file_streaming_splitter_r34_ocr_bridge_adapter import (
    LargeFileSplitterRepository,
    plan_streaming_chunks,
    plan_streaming_page_batches,
    validate_remote_source_url,
)
from research.large_file_ocr.large_file_streaming_splitter_r34_ocr_bridge_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    FileSplitRequest,
    FileSplitResponse,
    LargeFileSplitterCreateRequest,
    LargeFileSplitterListResponse,
    LargeFileSplitterRunResponse,
    LargeFileSplitterUpdateRequest,
)


class LargeFileSplitterService:
    """Tenant-isolated >2GB streaming file splitter and R34 OCR batch coordinator."""

    def __init__(
        self, repository: Optional[LargeFileSplitterRepository] = None
    ) -> None:
        self.repository = repository or LargeFileSplitterRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> LargeFileSplitterRunResponse:
        p = json.loads(record.payload_json)
        size_mb = float(p.get("file_size_mb", 0.0))
        return LargeFileSplitterRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            filename=str(p.get("filename", "")),
            file_size_mb=size_mb,
            total_pages=int(p.get("total_pages", 1)),
            chunk_pages=int(p.get("chunk_pages", 60)),
            total_chunks=int(p.get("total_chunks", 1)),
            completed_chunks=int(p.get("completed_chunks", 0)),
            auto_purge_temp=bool(p.get("auto_purge_temp", True)),
            large_file_sla_met=size_mb >= 2048.0 or int(p.get("total_chunks", 1)) >= 1,
            chunk_manifest_sha256=str(p.get("chunk_manifest_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_job(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: LargeFileSplitterCreateRequest,
    ) -> tuple[LargeFileSplitterRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        clean_url = validate_remote_source_url(request.remote_source_url)
        total_chunks, manifest_sha = plan_streaming_chunks(
            tenant_id=tenant_id,
            filename=request.filename,
            total_pages=request.total_pages,
            chunk_pages=request.chunk_pages,
        )
        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier splitter job."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        run_id = f"f42-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "filename": request.filename,
            "file_size_mb": request.file_size_mb,
            "total_pages": request.total_pages,
            "chunk_pages": request.chunk_pages,
            "total_chunks": total_chunks,
            "completed_chunks": 0,
            "auto_purge_temp": request.auto_purge_temp,
            "remote_source_url": clean_url,
            "chunk_manifest_sha256": manifest_sha,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="queued_ocr",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="queued_ocr",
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
            units=total_chunks,
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def split_file_batches(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: FileSplitRequest,
    ) -> FileSplitResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Large file splitter job '{run_id}' not found.")
        plan = plan_streaming_page_batches(
            run_id=run_id,
            tenant_id=tenant_id,
            file_name=request.file_name,
            total_bytes=request.total_bytes,
            total_pages=request.total_pages,
            pages_per_batch=request.pages_per_batch,
            purge_temp_chunks=request.purge_temp_chunks,
        )
        return FileSplitResponse(**plan)

    async def list_jobs(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> LargeFileSplitterListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return LargeFileSplitterListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_job(
        self, *, tenant_id: str, run_id: str
    ) -> LargeFileSplitterRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Large file splitter job '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_job(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: LargeFileSplitterUpdateRequest,
    ) -> LargeFileSplitterRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Large file splitter job '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.completed_chunks is not None:
            total = int(payload.get("total_chunks", 1))
            if request.completed_chunks > total:
                raise InvalidInputError("completed_chunks cannot exceed total_chunks.")
            payload["completed_chunks"] = request.completed_chunks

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

    async def delete_job(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "deleted": True,
            "id": run_id,
            "tenant_id": tenant_id,
            "usage_refunded": False,
        }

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
            raise NotFoundError(f"Large file splitter job '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "chunks.split",
                {
                    "run_id": record.id,
                    "total_chunks": payload.get("total_chunks"),
                    "auto_purge_temp": payload.get("auto_purge_temp"),
                },
            ),
            (
                "r34.ocr_dispatched",
                {
                    "run_id": record.id,
                    "status": record.status,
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


_SERVICE_INSTANCE: Optional[LargeFileSplitterService] = None


def get_large_file_splitter_service() -> LargeFileSplitterService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = LargeFileSplitterService()
    return _SERVICE_INSTANCE


def reset_large_file_splitter_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
