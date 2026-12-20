"""Service orchestration for R41-F64: Granular R22 ReBAC Source-Level & Notebook Permissions."""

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
from research.source_rebac_acl.source_rebac_acl_adapter import (
    SourceRebacAclRepository,
    filter_sources_by_rebac,
)
from research.source_rebac_acl.source_rebac_acl_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    SourceAclCreateRequest,
    SourceAclFilterRequest,
    SourceAclFilterResponse,
    SourceAclListResponse,
    SourceAclRunResponse,
    SourceAclUpdateRequest,
)


class SourceRebacAclService:
    """Orchestrates CRUD, ReBAC source filtering, SSE streaming, and health for R41-F64."""

    def __init__(self, repository: Optional[SourceRebacAclRepository] = None) -> None:
        self.repository = repository or SourceRebacAclRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> SourceAclRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        raw_roles = data.get("caller_source_roles", {})
        caller_source_roles = (
            {str(k): str(v) for k, v in raw_roles.items()}
            if isinstance(raw_roles, dict)
            else {}
        )
        return SourceAclRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            notebook_id=str(data.get("notebook_id", "nb-default")),
            policy_name=str(data.get("policy_name", "default-rebac-policy")),
            caller_role=str(data.get("caller_role", "viewer")),
            caller_source_roles=caller_source_roles,
            allowed_source_ids=[str(x) for x in data.get("allowed_source_ids", [])],
            denied_source_ids=[str(x) for x in data.get("denied_source_ids", [])],
            redacted_count=int(data.get("redacted_count", 0)),
            decision_sha256=str(data.get("decision_sha256", rec.audit_checksum)),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_policy_run(
        self,
        *,
        tenant_id: str,
        request: SourceAclCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> SourceAclRunResponse:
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

        run_id = f"acl-{uuid.uuid4().hex[:12]}"
        filtered = filter_sources_by_rebac(
            run_id=run_id,
            tenant_id=tenant_id,
            caller_role=request.caller_role,
            caller_source_roles=request.caller_source_roles,
            chunks=request.chunks,
        )
        payload: dict[str, Any] = {
            "notebook_id": request.notebook_id,
            "policy_name": request.policy_name,
            "caller_role": filtered["caller_role"],
            "caller_source_roles": request.caller_source_roles,
            "allowed_source_ids": filtered["allowed_source_ids"],
            "denied_source_ids": filtered["denied_source_ids"],
            "redacted_count": filtered["redacted_count"],
            "decision_sha256": filtered["decision_sha256"],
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
            audit_checksum=str(filtered["decision_sha256"]),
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
        self.spans.emit("r41_f64.create_policy_run", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_policy_runs(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> SourceAclListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return SourceAclListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_policy_run(
        self, *, tenant_id: str, run_id: str
    ) -> SourceAclRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"ReBAC ACL run '{run_id}' not found.")
        return self._to_response(rec)

    async def update_policy_run(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: SourceAclUpdateRequest,
    ) -> SourceAclRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"ReBAC ACL run '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.policy_name is not None:
            payload["policy_name"] = request.policy_name
        if request.caller_role is not None:
            payload["caller_role"] = request.caller_role
        if request.caller_source_roles is not None:
            payload["caller_source_roles"] = request.caller_source_roles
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

    async def delete_policy_run(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"ReBAC ACL run '{run_id}' not found.")
        return True

    async def filter_chunks(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: SourceAclFilterRequest,
    ) -> SourceAclFilterResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"ReBAC ACL run '{run_id}' not found.")
        result = filter_sources_by_rebac(
            run_id=run_id,
            tenant_id=tenant_id,
            caller_role=request.caller_role,
            caller_source_roles=request.caller_source_roles,
            chunks=request.chunks,
        )
        return SourceAclFilterResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"ReBAC ACL run '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.source_rebac_acl.evaluated",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[SourceRebacAclService] = None


def get_source_rebac_acl_service() -> SourceRebacAclService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = SourceRebacAclService()
    return _service_singleton
