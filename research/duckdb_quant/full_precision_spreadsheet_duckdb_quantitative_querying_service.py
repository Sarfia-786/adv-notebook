"""Execution service for R41-F43 (Full-Precision Spreadsheet & DuckDB Quantitative Querying)."""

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
from research.duckdb_quant.full_precision_spreadsheet_duckdb_quantitative_querying_adapter import (
    DuckdbQuantRepository,
    compute_query_plan_sha256,
    execute_sandboxed_sql,
    validate_readonly_sql,
)
from research.duckdb_quant.full_precision_spreadsheet_duckdb_quantitative_querying_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    DuckdbQuantCreateRequest,
    DuckdbQuantListResponse,
    DuckdbQuantRunResponse,
    DuckdbQuantUpdateRequest,
)


class DuckdbQuantService:
    """Tenant-isolated full-precision spreadsheet & quantitative SQL querying service."""

    def __init__(self, repository: Optional[DuckdbQuantRepository] = None) -> None:
        self.repository = repository or DuckdbQuantRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> DuckdbQuantRunResponse:
        p = json.loads(record.payload_json)
        truncated_rows = int(p.get("truncated_rows", 0))
        return DuckdbQuantRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            dataset_name=str(p.get("dataset_name", "")),
            sql_query=str(p.get("sql_query", "")),
            row_count=int(p.get("row_count", 0)),
            column_count=int(p.get("column_count", 0)),
            truncated_rows=truncated_rows,
            zero_truncation_sla_met=bool(
                p.get("zero_truncation_sla_met", truncated_rows == 0)
            ),
            query_plan_sha256=str(p.get("query_plan_sha256", "")),
            result_columns=[str(c) for c in p.get("result_columns", [])],
            result_rows=[dict(r) for r in p.get("result_rows", [])],
            execution_engine=str(p.get("execution_engine", "metadata_plan_only")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_query(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: DuckdbQuantCreateRequest,
    ) -> tuple[DuckdbQuantRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        sanitized_sql = validate_readonly_sql(request.sql_query)
        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier DuckDB query."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        exec_result = execute_sandboxed_sql(
            dataset_name=request.dataset_name,
            sql_query=sanitized_sql,
            dataset_rows=request.dataset_rows,
        )
        if exec_result["executed"]:
            effective_row_count = int(exec_result["row_count"])
            effective_col_count = int(exec_result["column_count"])
            effective_truncated = int(exec_result["truncated_rows"])
        else:
            effective_row_count = request.row_count
            effective_col_count = request.column_count
            effective_truncated = request.truncated_rows

        zero_truncation_sla_met = effective_truncated == 0
        query_plan_sha256 = compute_query_plan_sha256(
            tenant_id=tenant_id,
            dataset_name=request.dataset_name,
            sql_query=sanitized_sql,
            row_count=effective_row_count,
            column_count=effective_col_count,
        )
        status: str = "executed" if zero_truncation_sla_met else "aborted"
        run_id = f"f43-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "dataset_name": request.dataset_name,
            "sql_query": sanitized_sql,
            "row_count": effective_row_count,
            "column_count": effective_col_count,
            "truncated_rows": effective_truncated,
            "zero_truncation_sla_met": zero_truncation_sla_met,
            "query_plan_sha256": query_plan_sha256,
            "result_columns": exec_result["columns"],
            "result_rows": exec_result["rows"],
            "execution_engine": exec_result["engine"],
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=status,
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status=status,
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
            units=max(1, effective_row_count),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_queries(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> DuckdbQuantListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return DuckdbQuantListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_query(self, *, tenant_id: str, run_id: str) -> DuckdbQuantRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"DuckDB query '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_query(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: DuckdbQuantUpdateRequest,
    ) -> DuckdbQuantRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"DuckDB query '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.sql_query is not None:
            payload["sql_query"] = validate_readonly_sql(request.sql_query)

        truncated_rows = int(payload.get("truncated_rows", 0))
        zero_truncation_sla_met = truncated_rows == 0
        payload["zero_truncation_sla_met"] = zero_truncation_sla_met
        payload["query_plan_sha256"] = compute_query_plan_sha256(
            tenant_id=tenant_id,
            dataset_name=str(payload.get("dataset_name", "")),
            sql_query=str(payload.get("sql_query", "")),
            row_count=int(payload.get("row_count", 0)),
            column_count=int(payload.get("column_count", 0)),
        )

        next_status: str = (
            request.status_override
            if request.status_override is not None
            else ("executed" if zero_truncation_sla_met else "aborted")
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

    async def delete_query(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"DuckDB query '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "duckdb.plan_validated",
                {
                    "run_id": record.id,
                    "dataset_name": payload.get("dataset_name"),
                    "query_plan_sha256": payload.get("query_plan_sha256"),
                    "execution_engine": payload.get("execution_engine"),
                },
            ),
            (
                "duckdb.query_evaluated",
                {
                    "run_id": record.id,
                    "row_count": payload.get("row_count"),
                    "truncated_rows": payload.get("truncated_rows"),
                    "zero_truncation_sla_met": payload.get("zero_truncation_sla_met"),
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


_SERVICE_INSTANCE: Optional[DuckdbQuantService] = None


def get_duckdb_quant_service() -> DuckdbQuantService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = DuckdbQuantService()
    return _SERVICE_INSTANCE


def reset_duckdb_quant_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
