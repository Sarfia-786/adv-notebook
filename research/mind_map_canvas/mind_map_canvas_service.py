"""Execution service for R41-F58 (Interactive Mind-Map & Causal Concept Canvas)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from core.prod_kernel import (
    GENESIS_CHECKSUM,
    CloudEventEnvelope,
    OtelSpanRingBuffer,
    PersistedFeatureRecord,
    canonical_json,
    compute_audit_checksum,
    sha256_hex,
    utc_now_iso,
    validate_status_transition,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError
from research.mind_map_canvas.mind_map_canvas_adapter import (
    MindMapCanvasRepository,
    build_acl_causal_mind_map,
)
from research.mind_map_canvas.mind_map_canvas_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    CausalEdge,
    ConceptNode,
    MindMapCreateRequest,
    MindMapLayoutRequest,
    MindMapLayoutResponse,
    MindMapListResponse,
    MindMapRunResponse,
    MindMapUpdateRequest,
    PositionedConceptNode,
)

_FORBIDDEN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "archived": ("draft", "active"),
}


class MindMapCanvasService:
    """Tenant-isolated interactive mind-map & causal concept canvas service."""

    def __init__(
        self,
        repository: MindMapCanvasRepository | None = None,
        otel_buffer: OtelSpanRingBuffer | None = None,
    ) -> None:
        self.repository = repository or MindMapCanvasRepository()
        self.otel_buffer = otel_buffer or self.repository.otel_buffer

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> MindMapRunResponse:
        p: dict[str, Any] = json.loads(record.payload_json)
        nodes = [ConceptNode.model_validate(n) for n in p.get("nodes", [])]
        edges = [CausalEdge.model_validate(e) for e in p.get("edges", [])]
        positioned = [
            PositionedConceptNode.model_validate(n)
            for n in p.get("positioned_nodes", [])
        ]
        clusters_raw = p.get("clusters", {})
        clusters: dict[str, dict[str, Any]] = (
            {str(k): dict(v) for k, v in clusters_raw.items()}
            if isinstance(clusters_raw, dict)
            else {}
        )
        return MindMapRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            title=str(p.get("title", "")),
            caller_role=str(p.get("caller_role", "viewer")),
            zoom_level=int(p.get("zoom_level", 1)),
            nodes=nodes,
            edges=edges,
            positioned_nodes=positioned,
            denied_node_ids=[str(nid) for nid in p.get("denied_node_ids", [])],
            denied_edge_count=int(p.get("denied_edge_count", 0)),
            clusters=clusters,
            is_acyclic=bool(p.get("is_acyclic", True)),
            cycle_nodes=[str(nid) for nid in p.get("cycle_nodes", [])],
            topological_order=[str(nid) for nid in p.get("topological_order", [])],
            canvas_sha256=str(p.get("canvas_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_canvas(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: MindMapCreateRequest,
    ) -> tuple[MindMapRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier mind-map canvas."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        run_id = f"f58-{uuid.uuid4().hex[:16]}"
        layout = build_acl_causal_mind_map(
            run_id=run_id,
            tenant_id=tenant_id,
            caller_role=request.caller_role,
            zoom_level=request.zoom_level,
            nodes=request.nodes,
            edges=request.edges,
        )
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "title": request.title,
            "caller_role": layout["caller_role"],
            "zoom_level": layout["zoom_level"],
            "nodes": [n.model_dump() for n in request.nodes],
            "edges": [e.model_dump() for e in layout["edges"]],
            "positioned_nodes": [n.model_dump() for n in layout["positioned_nodes"]],
            "denied_node_ids": layout["denied_node_ids"],
            "denied_edge_count": layout["denied_edge_count"],
            "clusters": layout["clusters"],
            "is_acyclic": layout["is_acyclic"],
            "cycle_nodes": layout["cycle_nodes"],
            "topological_order": layout["topological_order"],
            "canvas_sha256": layout["canvas_sha256"],
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="active",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="active",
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
            units=max(1, len(request.nodes)),
            idempotency_key=clean_key,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.otel_buffer.emit(
            f"{FEATURE_ID}.create_canvas",
            {
                "tenant_id": tenant_id,
                "run_id": run_id,
                "node_count": len(request.nodes),
                "is_acyclic": layout["is_acyclic"],
            },
            duration_ms=elapsed_ms,
        )
        return self._to_response(record, replayed=False, latency_ms=elapsed_ms), False

    async def list_canvases(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
    ) -> MindMapListResponse:
        bounded_limit = min(max(limit, 1), 200)
        bounded_offset = max(offset, 0)
        rows = await self.repository.list_by_tenant(
            tenant_id,
            limit=bounded_limit,
            offset=bounded_offset,
            status=status,
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return MindMapListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=total,
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_canvas(self, *, tenant_id: str, run_id: str) -> MindMapRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Mind-map canvas '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_canvas(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: MindMapUpdateRequest,
    ) -> MindMapRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Mind-map canvas '{run_id}' not found.")

        next_status = (
            validate_status_transition(
                existing.status,
                request.status_override,
                forbidden_transitions=_FORBIDDEN_TRANSITIONS,
            )
            if request.status_override is not None
            else existing.status
        )

        payload: dict[str, Any] = json.loads(existing.payload_json)
        title = (
            request.title
            if request.title is not None
            else str(payload.get("title", ""))
        )
        caller_role = (
            request.caller_role
            if request.caller_role is not None
            else str(payload.get("caller_role", "viewer"))
        )
        zoom_level = (
            request.zoom_level
            if request.zoom_level is not None
            else int(payload.get("zoom_level", 1))
        )
        nodes = (
            request.nodes
            if request.nodes is not None
            else [ConceptNode.model_validate(n) for n in payload.get("nodes", [])]
        )
        edges = (
            request.edges
            if request.edges is not None
            else [CausalEdge.model_validate(e) for e in payload.get("edges", [])]
        )

        layout = build_acl_causal_mind_map(
            run_id=run_id,
            tenant_id=tenant_id,
            caller_role=caller_role,
            zoom_level=zoom_level,
            nodes=nodes,
            edges=edges,
        )
        next_payload: dict[str, Any] = {
            "title": title,
            "caller_role": layout["caller_role"],
            "zoom_level": layout["zoom_level"],
            "nodes": [n.model_dump() for n in nodes],
            "edges": [e.model_dump() for e in layout["edges"]],
            "positioned_nodes": [n.model_dump() for n in layout["positioned_nodes"]],
            "denied_node_ids": layout["denied_node_ids"],
            "denied_edge_count": layout["denied_edge_count"],
            "clusters": layout["clusters"],
            "is_acyclic": layout["is_acyclic"],
            "cycle_nodes": layout["cycle_nodes"],
            "topological_order": layout["topological_order"],
            "canvas_sha256": layout["canvas_sha256"],
        }
        payload_json = canonical_json(next_payload)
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

    async def compute_layout(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: MindMapLayoutRequest,
    ) -> MindMapLayoutResponse:
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Mind-map canvas '{run_id}' not found.")

        layout = build_acl_causal_mind_map(
            run_id=run_id,
            tenant_id=tenant_id,
            caller_role=request.caller_role,
            zoom_level=request.zoom_level,
            nodes=request.nodes,
            edges=request.edges,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.otel_buffer.emit(
            f"{FEATURE_ID}.compute_layout",
            {
                "tenant_id": tenant_id,
                "run_id": run_id,
                "caller_role": layout["caller_role"],
                "zoom_level": layout["zoom_level"],
                "is_acyclic": layout["is_acyclic"],
            },
            duration_ms=elapsed_ms,
        )
        return MindMapLayoutResponse(
            schema_version=CONTRACT_VERSION,
            run_id=run_id,
            tenant_id=tenant_id,
            caller_role=layout["caller_role"],
            zoom_level=layout["zoom_level"],
            nodes=layout["positioned_nodes"],
            edges=layout["edges"],
            denied_node_ids=layout["denied_node_ids"],
            denied_edge_count=layout["denied_edge_count"],
            clusters=layout["clusters"],
            is_acyclic=layout["is_acyclic"],
            cycle_nodes=layout["cycle_nodes"],
            topological_order=layout["topological_order"],
            canvas_sha256=layout["canvas_sha256"],
        )

    async def delete_canvas(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "deleted": True,
            "id": run_id,
            "tenant_id": tenant_id,
            "usage_refunded": False,
        }

    async def probe_healthz(self, tenant_id: str) -> dict[str, Any]:
        probe = await self.repository.probe_healthz(tenant_id)
        return {
            **probe,
            "schema_version": CONTRACT_VERSION,
            "status": "degraded" if probe.get("degraded") else "healthy",
            "otel_buffered_spans": self.otel_buffer.count,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Mind-map canvas '{run_id}' not found.")
        payload: dict[str, Any] = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "mind_map_canvas.acl_filtered",
                {
                    "run_id": record.id,
                    "caller_role": payload.get("caller_role"),
                    "denied_node_count": len(payload.get("denied_node_ids", [])),
                    "denied_edge_count": payload.get("denied_edge_count", 0),
                },
            ),
            (
                "mind_map_canvas.dag_validated",
                {
                    "run_id": record.id,
                    "is_acyclic": payload.get("is_acyclic", True),
                    "cycle_nodes": payload.get("cycle_nodes", []),
                    "topological_count": len(payload.get("topological_order", [])),
                },
            ),
            (
                "mind_map_canvas.laid_out",
                {
                    "run_id": record.id,
                    "status": record.status,
                    "cluster_count": len(payload.get("clusters", {})),
                    "canvas_sha256": payload.get("canvas_sha256", ""),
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


_SERVICE_INSTANCE: MindMapCanvasService | None = None


def get_mind_map_canvas_service() -> MindMapCanvasService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = MindMapCanvasService()
    return _SERVICE_INSTANCE


def reset_mind_map_canvas_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
