"""Execution service for R41-F44 (Cross-Notebook Federated Synthesis & Meta-Workspaces)."""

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
from research.meta_workspace.cross_notebook_federated_synthesis_meta_workspaces_adapter import (
    LATENCY_SLA_THRESHOLD_MS,
    MetaWorkspaceRepository,
    compute_federation_graph_digest,
    deduplicate_notebook_ids,
    execute_acl_federated_synthesis,
    resolve_effective_acl_scopes,
)
from research.meta_workspace.cross_notebook_federated_synthesis_meta_workspaces_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    FederatedSynthesizeRequest,
    FederatedSynthesizeResponse,
    MetaWorkspaceCreateRequest,
    MetaWorkspaceListResponse,
    MetaWorkspaceRunResponse,
    MetaWorkspaceUpdateRequest,
)


class MetaWorkspaceService:
    """Tenant-isolated cross-notebook federated synthesis & meta-workspace service."""

    def __init__(self, repository: Optional[MetaWorkspaceRepository] = None) -> None:
        self.repository = repository or MetaWorkspaceRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> MetaWorkspaceRunResponse:
        p: dict[str, Any] = json.loads(record.payload_json)
        raw_notebooks = p.get("notebook_ids", [])
        notebook_ids = (
            [str(item) for item in raw_notebooks]
            if isinstance(raw_notebooks, list)
            else []
        )
        raw_scopes = p.get("effective_acl_scopes", [])
        effective_scopes = (
            [str(item) for item in raw_scopes] if isinstance(raw_scopes, list) else []
        )
        return MetaWorkspaceRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            workspace_name=str(p.get("workspace_name", "")),
            notebook_ids=notebook_ids,
            effective_acl_scopes=effective_scopes,
            synthesis_query=str(p.get("synthesis_query", "")),
            query_latency_ms=float(p.get("query_latency_ms", 0.0)),
            latency_sla_met=bool(p.get("latency_sla_met", False)),
            federation_graph_sha256=str(p.get("federation_graph_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_workspace(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: MetaWorkspaceCreateRequest,
    ) -> tuple[MetaWorkspaceRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier meta-workspace."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        effective_scopes = resolve_effective_acl_scopes(
            actor_acl_scopes=request.actor_acl_scopes,
            required_acl_scopes=request.required_acl_scopes,
        )
        unique_notebooks = deduplicate_notebook_ids(request.notebook_ids)
        latency_sla_met = request.query_latency_ms < LATENCY_SLA_THRESHOLD_MS
        federation_graph_sha256 = compute_federation_graph_digest(
            tenant_id=tenant_id,
            workspace_name=request.workspace_name,
            notebook_ids=unique_notebooks,
            effective_acl_scopes=effective_scopes,
            synthesis_query=request.synthesis_query,
        )
        status: str = "synthesized"
        run_id = f"f44-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "workspace_name": request.workspace_name,
            "notebook_ids": unique_notebooks,
            "effective_acl_scopes": effective_scopes,
            "synthesis_query": request.synthesis_query,
            "query_latency_ms": request.query_latency_ms,
            "latency_sla_met": latency_sla_met,
            "federation_graph_sha256": federation_graph_sha256,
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
            units=max(1, len(unique_notebooks)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def synthesize_federated(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: FederatedSynthesizeRequest,
    ) -> FederatedSynthesizeResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Meta-workspace '{run_id}' not found.")
        result = execute_acl_federated_synthesis(
            run_id=run_id,
            tenant_id=tenant_id,
            query=request.query,
            caller_notebook_roles=request.caller_notebook_roles,
            snippets=request.snippets,
            top_k=request.top_k,
        )
        return FederatedSynthesizeResponse(**result)

    async def list_workspaces(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> MetaWorkspaceListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return MetaWorkspaceListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_workspace(
        self, *, tenant_id: str, run_id: str
    ) -> MetaWorkspaceRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Meta-workspace '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_workspace(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: MetaWorkspaceUpdateRequest,
    ) -> MetaWorkspaceRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Meta-workspace '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        if request.notebook_ids is not None:
            unique_notebooks = deduplicate_notebook_ids(request.notebook_ids)
            payload["notebook_ids"] = unique_notebooks
            raw_scopes = payload.get("effective_acl_scopes", [])
            effective_scopes = (
                [str(item) for item in raw_scopes]
                if isinstance(raw_scopes, list)
                else []
            )
            payload["federation_graph_sha256"] = compute_federation_graph_digest(
                tenant_id=tenant_id,
                workspace_name=str(payload.get("workspace_name", "")),
                notebook_ids=unique_notebooks,
                effective_acl_scopes=effective_scopes,
                synthesis_query=str(payload.get("synthesis_query", "")),
            )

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

    async def delete_workspace(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Meta-workspace '{run_id}' not found.")
        payload: dict[str, Any] = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "acl.intersected",
                {
                    "run_id": record.id,
                    "effective_acl_scopes": payload.get("effective_acl_scopes"),
                    "notebook_ids": payload.get("notebook_ids"),
                },
            ),
            (
                "federation.synthesized",
                {
                    "run_id": record.id,
                    "query_latency_ms": payload.get("query_latency_ms"),
                    "latency_sla_met": payload.get("latency_sla_met"),
                    "federation_graph_sha256": payload.get("federation_graph_sha256"),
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


_SERVICE_INSTANCE: Optional[MetaWorkspaceService] = None


def get_meta_workspace_service() -> MetaWorkspaceService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = MetaWorkspaceService()
    return _SERVICE_INSTANCE


def reset_meta_workspace_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
