"""Execution service for R41-F15 (Automated Contract, Load & Regression CI Suite)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from core.ci_suite.automated_contract_load_regression_ci_suite_adapter import (
    CiQualityRepository,
    evaluate_ci_quality_gate,
)
from core.ci_suite.automated_contract_load_regression_ci_suite_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    CiQualityCreateRequest,
    CiQualityListResponse,
    CiQualityRunResponse,
    CiQualityUpdateRequest,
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


class CiQualityService:
    """Tenant-isolated automated contract, load, and regression CI quality service."""

    def __init__(self, repository: Optional[CiQualityRepository] = None) -> None:
        self.repository = repository or CiQualityRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> CiQualityRunResponse:
        payload: dict[str, Any] = json.loads(record.payload_json)
        raw_reasons = payload.get("failure_reasons", [])
        failure_reasons = [str(reason) for reason in raw_reasons]
        return CiQualityRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            commit_sha=str(payload.get("commit_sha", "")),
            branch=str(payload.get("branch", "")),
            total_passed=int(payload.get("total_passed", 0)),
            total_failed=int(payload.get("total_failed", 0)),
            total_skipped=int(payload.get("total_skipped", 0)),
            gate_passed=bool(payload.get("gate_passed", False)),
            failure_reasons=failure_reasons,
            snapshot_digest=str(payload.get("snapshot_digest", "")),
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
        request: CiQualityCreateRequest,
    ) -> tuple[CiQualityRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier CI quality snapshot payload."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        (
            gate_passed,
            total_passed,
            total_failed,
            total_skipped,
            failure_reasons,
            snapshot_digest,
        ) = evaluate_ci_quality_gate(
            checks=request.checks,
            max_p95_latency_ms=request.max_p95_latency_ms,
        )

        status = "passed" if gate_passed else "failed"
        run_id = f"ciq-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "commit_sha": request.commit_sha,
            "branch": request.branch,
            "max_p95_latency_ms": request.max_p95_latency_ms,
            "checks": [check.model_dump() for check in request.checks],
            "total_passed": total_passed,
            "total_failed": total_failed,
            "total_skipped": total_skipped,
            "gate_passed": gate_passed,
            "failure_reasons": failure_reasons,
            "snapshot_digest": snapshot_digest,
            "metadata": request.metadata,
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
            created_at=now,
            updated_at=now,
        )
        saved = await self.repository.create(record)
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=saved.id,
            units=max(1, len(request.checks)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                saved,
                replayed=False,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            ),
            False,
        )

    async def get_snapshot(
        self, *, tenant_id: str, run_id: str
    ) -> CiQualityRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"CI quality snapshot '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_snapshots(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> CiQualityListResponse:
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
        return CiQualityListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_snapshot(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: CiQualityUpdateRequest,
    ) -> CiQualityRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"CI quality snapshot '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        if request.notes is not None:
            payload["notes"] = request.notes
        if request.status_override is not None:
            payload["status_override"] = request.status_override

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

    async def delete_snapshot(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        snapshot = await self.get_snapshot(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "ci.checks.aggregated",
                {
                    "commit_sha": snapshot.commit_sha,
                    "branch": snapshot.branch,
                    "total_passed": snapshot.total_passed,
                    "total_failed": snapshot.total_failed,
                    "total_skipped": snapshot.total_skipped,
                },
            ),
            (
                "ci.gate.evaluated",
                {
                    "gate_passed": snapshot.gate_passed,
                    "failure_reasons": snapshot.failure_reasons,
                    "snapshot_digest": snapshot.snapshot_digest,
                },
            ),
            (
                "ci.snapshot.persisted",
                {
                    "status": snapshot.status,
                    "version": snapshot.version,
                    "audit_checksum": snapshot.audit_checksum,
                },
            ),
        ]
        for stage, details in stages:
            env = CloudEventEnvelope(
                source=CANONICAL_ROUTE,
                type=EVENT_TYPE,
                subject=snapshot.id,
                data={"stage": stage, "tenant_id": tenant_id, **details},
            )
            yield env.to_sse_frame()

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


_DEFAULT_SERVICE: Optional[CiQualityService] = None


def get_ci_quality_service() -> CiQualityService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = CiQualityService()
    return _DEFAULT_SERVICE
