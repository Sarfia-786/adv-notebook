"""Execution service for R41-F28 (R42 LightRAG Multi-Hop Context Enrichment)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from ai.graph_rag.r42_lightrag_multi_hop_context_enrichment_adapter import (
    LightRagMultiHopRepository,
    compute_graph_digest,
    deduplicate_edges,
    query_multihop_graph,
    validate_dag_acyclic,
)
from ai.graph_rag.r42_lightrag_multi_hop_context_enrichment_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    GraphEdgeInput,
    LightRagCreateRequest,
    LightRagListResponse,
    LightRagQueryRequest,
    LightRagQueryResponse,
    LightRagRunResponse,
    LightRagUpdateRequest,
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


class LightRagMultiHopService:
    """Tenant-isolated LightRAG multi-hop context enrichment service."""

    def __init__(self, repository: Optional[LightRagMultiHopRepository] = None) -> None:
        self.repository = repository or LightRagMultiHopRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> LightRagRunResponse:
        p: dict[str, Any] = json.loads(record.payload_json)
        raw_entities = p.get("reachable_entities", [])
        reachable_entities = [str(item) for item in raw_entities]
        raw_distances = p.get("hop_distances", {})
        hop_distances = {str(k): int(v) for k, v in dict(raw_distances).items()}
        raw_scores = p.get("hop_scores", {})
        hop_scores = {str(k): float(v) for k, v in dict(raw_scores).items()}
        return LightRagRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            graph_name=str(p.get("graph_name", "")),
            seed_entity=str(p.get("seed_entity", "")),
            max_hops=int(p.get("max_hops", 2)),
            enforce_dag=bool(p.get("enforce_dag", True)),
            reachable_entities=reachable_entities,
            hop_distances=hop_distances,
            hop_scores=hop_scores,
            hop_count=int(p.get("hop_count", 0)),
            edge_count=int(p.get("edge_count", 0)),
            graph_digest_sha256=str(p.get("graph_digest_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_enrichment(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: LightRagCreateRequest,
    ) -> tuple[LightRagRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier graph enrichment."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        deduped_edges = deduplicate_edges(request.edges)
        if request.enforce_dag:
            validate_dag_acyclic(deduped_edges)

        reachable_entities, hop_distances, hop_scores, _paths = query_multihop_graph(
            request.seed_entity,
            deduped_edges,
            request.max_hops,
        )
        hop_count = max(hop_distances.values(), default=0)
        graph_digest = compute_graph_digest(
            tenant_id=tenant_id,
            graph_name=request.graph_name,
            seed_entity=request.seed_entity,
            max_hops=request.max_hops,
            edges=deduped_edges,
        )
        status = "enriched"
        run_id = f"f28-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "graph_name": request.graph_name,
            "seed_entity": request.seed_entity,
            "max_hops": request.max_hops,
            "enforce_dag": request.enforce_dag,
            "edges": [edge.model_dump() for edge in deduped_edges],
            "reachable_entities": reachable_entities,
            "hop_distances": hop_distances,
            "hop_scores": hop_scores,
            "hop_count": hop_count,
            "edge_count": len(deduped_edges),
            "graph_digest_sha256": graph_digest,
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
            units=max(1, len(deduped_edges)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def query_graph(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: LightRagQueryRequest,
    ) -> LightRagQueryResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Graph enrichment '{run_id}' not found.")
        payload: dict[str, Any] = json.loads(record.payload_json)
        edges = [GraphEdgeInput.model_validate(e) for e in payload.get("edges", [])]
        seed = (
            request.seed_entity
            if request.seed_entity is not None
            else str(payload.get("seed_entity", ""))
        )
        reachable_entities, hop_distances, hop_scores, paths = query_multihop_graph(
            seed,
            edges,
            request.max_hops,
        )
        return LightRagQueryResponse(
            schema_version=CONTRACT_VERSION,
            run_id=record.id,
            seed_entity=seed,
            max_hops=request.max_hops,
            reachable_entities=reachable_entities,
            hop_distances=hop_distances,
            hop_scores=hop_scores,
            paths=paths,
        )

    async def list_enrichments(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> LightRagListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return LightRagListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_enrichment(
        self, *, tenant_id: str, run_id: str
    ) -> LightRagRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Graph enrichment '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_enrichment(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: LightRagUpdateRequest,
    ) -> LightRagRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Graph enrichment '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        edges = [GraphEdgeInput.model_validate(e) for e in payload.get("edges", [])]
        if request.add_edges:
            edges.extend(request.add_edges)
        edges = deduplicate_edges(edges)

        max_hops = (
            request.max_hops
            if request.max_hops is not None
            else int(payload.get("max_hops", 2))
        )
        enforce_dag = bool(payload.get("enforce_dag", True))
        if enforce_dag:
            validate_dag_acyclic(edges)

        seed_entity = str(payload.get("seed_entity", ""))
        graph_name = str(payload.get("graph_name", ""))
        reachable_entities, hop_distances, hop_scores, _paths = query_multihop_graph(
            seed_entity,
            edges,
            max_hops,
        )
        hop_count = max(hop_distances.values(), default=0)
        graph_digest = compute_graph_digest(
            tenant_id=tenant_id,
            graph_name=graph_name,
            seed_entity=seed_entity,
            max_hops=max_hops,
            edges=edges,
        )

        payload["edges"] = [edge.model_dump() for edge in edges]
        payload["max_hops"] = max_hops
        payload["reachable_entities"] = reachable_entities
        payload["hop_distances"] = hop_distances
        payload["hop_scores"] = hop_scores
        payload["hop_count"] = hop_count
        payload["edge_count"] = len(edges)
        payload["graph_digest_sha256"] = graph_digest

        next_status: str = (
            request.status_override
            if request.status_override is not None
            else "enriched"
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

    async def delete_enrichment(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Graph enrichment '{run_id}' not found.")
        payload: dict[str, Any] = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "graph.dag_validated",
                {
                    "run_id": record.id,
                    "edge_count": payload.get("edge_count"),
                    "enforce_dag": payload.get("enforce_dag"),
                },
            ),
            (
                "graph.multihop_enriched",
                {
                    "run_id": record.id,
                    "hop_count": payload.get("hop_count"),
                    "reachable_entities": payload.get("reachable_entities"),
                    "graph_digest_sha256": payload.get("graph_digest_sha256"),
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


_SERVICE_INSTANCE: Optional[LightRagMultiHopService] = None


def get_lightrag_multihop_service() -> LightRagMultiHopService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = LightRagMultiHopService()
    return _SERVICE_INSTANCE


def reset_lightrag_multihop_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
