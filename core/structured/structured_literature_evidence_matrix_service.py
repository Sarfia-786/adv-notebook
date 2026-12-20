"""Execution service for R41-F07 (Structured Literature Evidence Matrix)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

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
from core.structured.structured_literature_evidence_matrix_adapter import (
    EvidenceMatrixRepository,
    build_evidence_matrix,
    validate_webhook_url,
)
from core.structured.structured_literature_evidence_matrix_schema import (
    CANONICAL_ROUTE,
    EVENT_TYPE,
    FEATURE_ID,
    EvidenceCellInput,
    EvidenceMatrixCreateRequest,
    EvidenceMatrixListResponse,
    EvidenceMatrixRunResponse,
    EvidenceMatrixUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class EvidenceMatrixService:
    """Tenant-isolated deterministic Structured Literature Evidence Matrix service."""

    def __init__(self, repository: Optional[EvidenceMatrixRepository] = None) -> None:
        self.repository = repository or EvidenceMatrixRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> EvidenceMatrixRunResponse:
        payload = json.loads(record.payload_json)
        return EvidenceMatrixRunResponse(
            schema_version=SCHEMA_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            matrix_title=str(payload.get("matrix_title", "")),
            columns=[str(col) for col in payload.get("columns", [])],
            row_count=int(payload.get("row_count", 0)),
            cell_count=int(payload.get("cell_count", 0)),
            matrix_digest=str(payload.get("matrix_digest", "")),
            webhook_url=payload.get("webhook_url"),
            schedule_cron=payload.get("schedule_cron"),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_matrix(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: EvidenceMatrixCreateRequest,
    ) -> tuple[EvidenceMatrixRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        webhook_url = validate_webhook_url(request.webhook_url)
        fingerprint = sha256_hex(canonical_json(request.model_dump()))

        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' was already used with a different payload."
                )
            elapsed = (time.perf_counter() - t0) * 1000.0
            return (
                self._to_response(existing, replayed=True, latency_ms=elapsed),
                True,
            )

        row_count, cell_count, matrix_digest, normalized_cells = build_evidence_matrix(
            request.columns, request.cells
        )

        run_id = f"evmat-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "matrix_title": request.matrix_title,
            "columns": list(request.columns),
            "cells": normalized_cells,
            "row_count": row_count,
            "cell_count": cell_count,
            "matrix_digest": matrix_digest,
            "webhook_url": webhook_url,
            "schedule_cron": request.schedule_cron,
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
            units=max(1, cell_count),
            idempotency_key=clean_key,
        )
        elapsed = (time.perf_counter() - t0) * 1000.0
        return (
            self._to_response(saved, replayed=False, latency_ms=elapsed),
            False,
        )

    async def get_matrix(
        self, *, tenant_id: str, run_id: str
    ) -> EvidenceMatrixRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Evidence matrix '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_matrices(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> EvidenceMatrixListResponse:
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
        return EvidenceMatrixListResponse(
            schema_version=SCHEMA_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_matrix(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: EvidenceMatrixUpdateRequest,
    ) -> EvidenceMatrixRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Evidence matrix '{run_id}' not found.")
        payload = json.loads(existing.payload_json)
        if request.additional_cells:
            columns = [str(col) for col in payload.get("columns", [])]
            existing_cells = [
                EvidenceCellInput(**cell_data)
                for cell_data in payload.get("cells", [])
                if isinstance(cell_data, dict)
            ]
            merged_cells = existing_cells + list(request.additional_cells)
            row_count, cell_count, matrix_digest, normalized_cells = (
                build_evidence_matrix(columns, merged_cells)
            )
            payload["cells"] = normalized_cells
            payload["row_count"] = row_count
            payload["cell_count"] = cell_count
            payload["matrix_digest"] = matrix_digest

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

    async def delete_matrix(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": SCHEMA_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        matrix = await self.get_matrix(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "matrix.validated",
                {
                    "matrix_title": matrix.matrix_title,
                    "columns": matrix.columns,
                },
            ),
            (
                "matrix.compiled",
                {
                    "row_count": matrix.row_count,
                    "cell_count": matrix.cell_count,
                    "matrix_digest": matrix.matrix_digest,
                },
            ),
            (
                "matrix.completed",
                {
                    "status": matrix.status,
                    "version": matrix.version,
                    "audit_checksum": matrix.audit_checksum,
                },
            ),
        ]
        for stage, details in stages:
            env = CloudEventEnvelope(
                source=CANONICAL_ROUTE,
                type=EVENT_TYPE,
                subject=matrix.id,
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


_DEFAULT_SERVICE: Optional[EvidenceMatrixService] = None


def get_evidence_matrix_service() -> EvidenceMatrixService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = EvidenceMatrixService()
    return _DEFAULT_SERVICE
