"""Execution service for R41-F09 (R22 Authzed ReBAC & Tenant Isolation)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from auth.rebac.r22_authzed_rebac_tenant_isolation_adapter import (
    RebacRepository,
    evaluate_rebac_access,
    evaluate_rebac_check,
)
from auth.rebac.r22_authzed_rebac_tenant_isolation_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    RebacCreateRequest,
    RebacEvaluateRequest,
    RebacEvaluateResponse,
    RebacListResponse,
    RebacRunResponse,
    RebacUpdateRequest,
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


class RebacService:
    """Tenant-isolated ReBAC check & transactional outbox service."""

    def __init__(self, repository: Optional[RebacRepository] = None) -> None:
        self.repository = repository or RebacRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> RebacRunResponse:
        payload = json.loads(record.payload_json)
        return RebacRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            resource_ref=str(payload.get("resource_ref", "")),
            permission=str(payload.get("permission", "")),
            subject_id=str(payload.get("subject_id", "")),
            allowed=bool(payload.get("allowed", False)),
            matched_relation=payload.get("matched_relation"),
            zed_token=str(payload.get("zed_token", "")),
            outbox_event_id=str(payload.get("outbox_event_id", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def evaluate_check(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: RebacCreateRequest,
    ) -> tuple[RebacRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier ReBAC check."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        allowed, matched_rel, next_zed = evaluate_rebac_check(
            tenant_id=tenant_id,
            resource_type=request.resource_type,
            resource_id=request.resource_id,
            permission=request.permission,
            subject_id=request.subject_id,
            tuples=request.tuples,
            prior_zed_token=request.zed_token,
        )
        run_id = f"r22-{uuid.uuid4().hex[:16]}"
        outbox_id = f"outbox-{uuid.uuid4().hex[:12]}"
        status = "allowed" if allowed else "denied"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "resource_type": request.resource_type,
            "resource_id": request.resource_id,
            "resource_ref": f"{request.resource_type}:{request.resource_id}",
            "permission": request.permission,
            "subject_id": request.subject_id,
            "allowed": allowed,
            "matched_relation": matched_rel,
            "zed_token": next_zed,
            "outbox_event_id": outbox_id,
            "tuples": [t.model_dump() for t in request.tuples],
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
            units=1,
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                saved, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def evaluate_access(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: RebacEvaluateRequest,
    ) -> RebacEvaluateResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"ReBAC check '{run_id}' not found.")
        result = evaluate_rebac_access(
            tenant_id=tenant_id,
            subject_id=request.subject_id,
            relation=request.relation,
            resource_type=request.resource_type,
            resource_id=request.resource_id,
            tuples=request.tuples,
        )
        return RebacEvaluateResponse(
            schema_version=CONTRACT_VERSION,
            run_id=record.id,
            tenant_id=record.tenant_id,
            allowed=bool(result["allowed"]),
            zed_token=str(result["zed_token"]),
            matched_path=list(result["matched_path"]),
            evaluated_tuples=int(result["evaluated_tuples"]),
        )

    async def get_check(self, *, tenant_id: str, run_id: str) -> RebacRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"ReBAC check '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_checks(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> RebacListResponse:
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
        return RebacListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_check(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: RebacUpdateRequest,
    ) -> RebacRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"ReBAC check '{run_id}' not found.")
        payload = json.loads(existing.payload_json)
        allowed, matched_rel, next_zed = evaluate_rebac_check(
            tenant_id=tenant_id,
            resource_type=str(payload["resource_type"]),
            resource_id=str(payload["resource_id"]),
            permission=str(payload["permission"]),
            subject_id=str(payload["subject_id"]),
            tuples=request.tuples,
            prior_zed_token=str(payload.get("zed_token", "")),
        )
        payload["allowed"] = allowed
        payload["matched_relation"] = matched_rel
        payload["zed_token"] = next_zed
        payload["tuples"] = [t.model_dump() for t in request.tuples]
        next_status = request.status_override or ("allowed" if allowed else "denied")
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

    async def delete_check(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_check(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "rebac.evaluated",
                {"allowed": run.allowed, "matched_relation": run.matched_relation},
            ),
            (
                "outbox.enqueued",
                {"outbox_event_id": run.outbox_event_id, "zed_token": run.zed_token},
            ),
            (
                "audit.sealed",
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
            "schema_version": CONTRACT_VERSION,
            "status": "degraded" if degraded else "healthy",
            "circuit_state": breaker.state.value,
            "failure_count": breaker.failure_count,
            "otel_buffered_spans": self.repository.otel_buffer.count,
        }


_DEFAULT_SERVICE: Optional[RebacService] = None


def get_rebac_service() -> RebacService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = RebacService()
    return _DEFAULT_SERVICE
