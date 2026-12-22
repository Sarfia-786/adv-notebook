"""Execution service for R41-F01 (R42 Graph RAG Cross-Notebook Engine)."""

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
from core.r42.r42_graph_rag_cross_notebook_engine_adapter import (
    GraphRagRepository,
    compile_deterministic_dag,
    execute_dag_pipeline,
    validate_optional_callback_url,
)
from core.r42.r42_graph_rag_cross_notebook_engine_schema import (
    CANONICAL_ROUTE,
    EVENT_TYPE,
    FEATURE_ID,
    GraphRagCreateRequest,
    GraphRagListResponse,
    GraphRagRunResponse,
    GraphRagUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class GraphRagService:
    """Tenant-isolated deterministic Graph RAG orchestration service."""

    def __init__(self, repository: Optional[GraphRagRepository] = None) -> None:
        self.repository = repository or GraphRagRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> GraphRagRunResponse:
        payload = json.loads(record.payload_json)
        return GraphRagRunResponse(
            schema_version=SCHEMA_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            query=str(payload.get("query", "")),
            notebook_ids=list(payload.get("notebook_ids", [])),
            topological_order=list(payload.get("topological_order", [])),
            dag_depth=int(payload.get("dag_depth", 0)),
            matched_source_count=int(payload.get("matched_source_count", 0)),
            graph_digest=str(payload.get("graph_digest", "")),
            executed_steps=list(payload.get("executed_steps", [])),
            synthesized_answer=str(payload.get("synthesized_answer", "")),
            callback_url=payload.get("callback_url"),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_run(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: GraphRagCreateRequest,
    ) -> tuple[GraphRagRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        callback_url = validate_optional_callback_url(request.callback_url)
        fingerprint = sha256_hex(canonical_json(request.model_dump()))

        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' was already used with a different payload."
                )
            elapsed = (time.perf_counter() - t0) * 1000.0
            return self._to_response(existing, replayed=True, latency_ms=elapsed), True

        topo_order, dag_depth, graph_digest = compile_deterministic_dag(
            request.dag_nodes, request.notebook_ids
        )
        matched_sources = await self.repository.count_accessible_sources(
            tenant_id, request.notebook_ids
        )
        executed_steps, synthesized_answer = execute_dag_pipeline(
            execution_order=topo_order,
            nodes=request.dag_nodes,
            query_text=request.query,
            source_snippets=request.source_snippets,
        )

        run_id = f"r42-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "query": request.query,
            "notebook_ids": request.notebook_ids,
            "topological_order": topo_order,
            "dag_depth": dag_depth,
            "matched_source_count": matched_sources,
            "graph_digest": graph_digest,
            "executed_steps": executed_steps,
            "synthesized_answer": synthesized_answer,
            "max_hops": request.max_hops,
            "top_k": request.top_k,
            "callback_url": callback_url,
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
            units=max(1, len(topo_order)),
            idempotency_key=clean_key,
        )
        elapsed = (time.perf_counter() - t0) * 1000.0
        return self._to_response(saved, replayed=False, latency_ms=elapsed), False

    async def get_run(self, *, tenant_id: str, run_id: str) -> GraphRagRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Graph RAG run '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_runs(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> GraphRagListResponse:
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
        return GraphRagListResponse(
            schema_version=SCHEMA_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_run(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: GraphRagUpdateRequest,
    ) -> GraphRagRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Graph RAG run '{run_id}' not found.")
        payload = json.loads(existing.payload_json)
        if request.query is not None:
            payload["query"] = request.query
        if request.dag_nodes is not None:
            topo_order, dag_depth, graph_digest = compile_deterministic_dag(
                request.dag_nodes, list(payload.get("notebook_ids", []))
            )
            payload["topological_order"] = topo_order
            payload["dag_depth"] = dag_depth
            payload["graph_digest"] = graph_digest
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

    async def delete_run(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": SCHEMA_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_run(tenant_id=tenant_id, run_id=run_id)
        stages = [
            (
                "dag.compiled",
                {
                    "topological_order": run.topological_order,
                    "dag_depth": run.dag_depth,
                },
            ),
            (
                "graph.grounded",
                {
                    "matched_source_count": run.matched_source_count,
                    "graph_digest": run.graph_digest,
                },
            ),
            (
                "run.completed",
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
            "schema_version": SCHEMA_VERSION,
            "status": "degraded" if degraded else "healthy",
            "circuit_state": breaker.state.value,
            "failure_count": breaker.failure_count,
            "otel_buffered_spans": self.repository.otel_buffer.count,
        }


_DEFAULT_SERVICE: Optional[GraphRagService] = None


def get_graph_rag_service() -> GraphRagService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = GraphRagService()
    return _DEFAULT_SERVICE
