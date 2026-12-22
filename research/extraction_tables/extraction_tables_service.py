"""Execution service for R41-F59 (Structured Extraction Tables - Lit Review / Due Diligence)."""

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
    validate_status_transition,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError
from research.extraction_tables.extraction_tables_adapter import (
    ExtractionTableRepository,
    extract_cited_matrix,
)
from research.extraction_tables.extraction_tables_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    ExtractionColumnSpec,
    ExtractionGridRequest,
    ExtractionGridResponse,
    ExtractionRow,
    ExtractionTableCreateRequest,
    ExtractionTableListResponse,
    ExtractionTableRunResponse,
    ExtractionTableUpdateRequest,
)


class ExtractionTablesService:
    """Tenant-isolated structured extraction table service with cited grounding."""

    def __init__(self, repository: Optional[ExtractionTableRepository] = None) -> None:
        self.repository = repository or ExtractionTableRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> ExtractionTableRunResponse:
        p = json.loads(record.payload_json)
        columns = [
            ExtractionColumnSpec.model_validate(col) for col in p.get("columns", [])
        ]
        last_extraction = p.get("last_extraction")
        return ExtractionTableRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            title=str(p.get("title", "")),
            description=str(p.get("description", "")),
            columns=columns,
            document_count=int(p.get("document_count", 0)),
            completeness_ratio=float(p.get("completeness_ratio", 0.0)),
            missing_cell_count=int(p.get("missing_cell_count", 0)),
            matrix_sha256=str(p.get("matrix_sha256", "")),
            last_extraction=last_extraction
            if isinstance(last_extraction, dict)
            else None,
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_table(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: ExtractionTableCreateRequest,
    ) -> tuple[ExtractionTableRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier extraction table."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        run_id = f"f59-{uuid.uuid4().hex[:16]}"
        last_extraction: Optional[dict[str, Any]] = None
        completeness_ratio = 0.0
        missing_cell_count = 0
        matrix_sha256 = ""
        initial_status = "draft"

        if request.columns and request.documents:
            last_extraction = extract_cited_matrix(
                run_id=run_id,
                tenant_id=tenant_id,
                columns=request.columns,
                documents=request.documents,
            )
            completeness_ratio = float(last_extraction["completeness_ratio"])
            missing_cell_count = int(last_extraction["missing_cell_count"])
            matrix_sha256 = str(last_extraction["matrix_sha256"])
            initial_status = "active"

        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "title": request.title,
            "description": request.description,
            "columns": [col.model_dump() for col in request.columns],
            "document_count": len(request.documents),
            "completeness_ratio": completeness_ratio,
            "missing_cell_count": missing_cell_count,
            "matrix_sha256": matrix_sha256,
            "last_extraction": last_extraction,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=initial_status,
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status=initial_status,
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
            units=max(1, len(request.documents)),
            idempotency_key=clean_key,
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repository.otel_buffer.emit(
            "r41_f59.create_table",
            attributes={
                "feature_id": FEATURE_ID,
                "tenant_id": tenant_id,
                "run_id": run_id,
                "column_count": len(request.columns),
                "document_count": len(request.documents),
                "latency_ms": round(latency_ms, 3),
            },
        )
        return self._to_response(record, replayed=False, latency_ms=latency_ms), False

    async def list_tables(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> ExtractionTableListResponse:
        t0 = time.perf_counter()
        records = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        elapsed = (time.perf_counter() - t0) * 1000.0
        return ExtractionTableListResponse(
            items=[self._to_response(r, latency_ms=elapsed) for r in records],
            total=total,
            limit=limit,
            offset=offset,
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_table(
        self, *, tenant_id: str, run_id: str
    ) -> ExtractionTableRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Extraction table '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_table(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: ExtractionTableUpdateRequest,
    ) -> ExtractionTableRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Extraction table '{run_id}' not found.")
        if existing.version != request.expected_version:
            raise ConflictError(
                f"Optimistic lock mismatch: expected version {request.expected_version}, found {existing.version}."
            )
        p = json.loads(existing.payload_json)
        if request.title is not None:
            p["title"] = request.title
        if request.description is not None:
            p["description"] = request.description
        if request.columns is not None:
            p["columns"] = [col.model_dump() for col in request.columns]

        next_status = request.status_override or existing.status
        validated_status = validate_status_transition(existing.status, next_status)
        new_version = existing.version + 1
        new_payload_json = canonical_json(p)
        new_checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=validated_status,
            version=new_version,
            payload_json=new_payload_json,
            previous_checksum=existing.audit_checksum,
        )
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=validated_status,
            payload_json=new_payload_json,
            audit_checksum=new_checksum,
        )
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def delete_table(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        t0 = time.perf_counter()
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Extraction table '{run_id}' not found.")
        return {
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_ledger_refunded": False,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }

    async def run_extraction(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: ExtractionGridRequest,
    ) -> ExtractionGridResponse:
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Extraction table '{run_id}' not found.")

        matrix = extract_cited_matrix(
            run_id=run_id,
            tenant_id=tenant_id,
            columns=request.columns,
            documents=request.documents,
        )

        p = json.loads(existing.payload_json)
        p["columns"] = [col.model_dump() for col in request.columns]
        p["document_count"] = len(request.documents)
        p["completeness_ratio"] = float(matrix["completeness_ratio"])
        p["missing_cell_count"] = int(matrix["missing_cell_count"])
        p["matrix_sha256"] = str(matrix["matrix_sha256"])
        p["last_extraction"] = matrix

        next_status = validate_status_transition(existing.status, "active")
        new_version = existing.version + 1
        new_payload_json = canonical_json(p)
        new_checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=next_status,
            version=new_version,
            payload_json=new_payload_json,
            previous_checksum=existing.audit_checksum,
        )
        await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=existing.version,
            status=next_status,
            payload_json=new_payload_json,
            audit_checksum=new_checksum,
        )

        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repository.otel_buffer.emit(
            "r41_f59.run_extraction",
            attributes={
                "feature_id": FEATURE_ID,
                "tenant_id": tenant_id,
                "run_id": run_id,
                "completeness_ratio": matrix["completeness_ratio"],
                "missing_cell_count": matrix["missing_cell_count"],
                "latency_ms": round(latency_ms, 3),
            },
        )
        return ExtractionGridResponse(
            schema_version=CONTRACT_VERSION,
            run_id=str(matrix["run_id"]),
            tenant_id=str(matrix["tenant_id"]),
            columns=[str(c) for c in matrix["columns"]],
            rows=[ExtractionRow.model_validate(r) for r in matrix["rows"]],
            completeness_ratio=float(matrix["completeness_ratio"]),
            missing_cell_count=int(matrix["missing_cell_count"]),
            total_cell_count=int(matrix["total_cell_count"]),
            csv_export=str(matrix["csv_export"]),
            matrix_sha256=str(matrix["matrix_sha256"]),
        )

    async def health_status(self, tenant_id: str) -> dict[str, Any]:
        return await self.repository.probe_healthz(tenant_id)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Extraction table '{run_id}' not found.")
        resp = self._to_response(record)
        for stage in ("created", "extracted", resp.status):
            env = CloudEventEnvelope(
                type=EVENT_TYPE,
                source=CANONICAL_ROUTE,
                subject=run_id,
                data={
                    "stage": stage,
                    "run_id": run_id,
                    "completeness_ratio": resp.completeness_ratio,
                    "missing_cell_count": resp.missing_cell_count,
                    "matrix_sha256": resp.matrix_sha256,
                },
            )
            yield env.to_sse_frame()


_service_singleton: Optional[ExtractionTablesService] = None


def get_extraction_tables_service() -> ExtractionTablesService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = ExtractionTablesService()
    return _service_singleton
