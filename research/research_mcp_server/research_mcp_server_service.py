"""Service orchestration for R41-F73: Production Research-Notebook MCP Server for Agents."""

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
from research.research_mcp_server.research_mcp_server_adapter import (
    MCP_TOOL_REGISTRY,
    ResearchMcpServerRepository,
    invoke_scoped_mcp_tool,
)
from research.research_mcp_server.research_mcp_server_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    McpServerCreateRequest,
    McpServerListResponse,
    McpServerRunResponse,
    McpServerUpdateRequest,
    McpToolInvokeRequest,
    McpToolInvokeResponse,
)


class ResearchMcpServerService:
    """Orchestrates CRUD, scoped MCP tool invocation, SSE streaming, and health for R41-F73."""

    def __init__(
        self, repository: Optional[ResearchMcpServerRepository] = None
    ) -> None:
        self.repository = repository or ResearchMcpServerRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> McpServerRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return McpServerRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            server_name=str(data.get("server_name", "")),
            notebook_id=str(data.get("notebook_id", "nb-default")),
            allowed_scopes=list(data.get("allowed_scopes", [])),
            tool_count=int(data.get("tool_count", len(MCP_TOOL_REGISTRY))),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_server(
        self,
        *,
        tenant_id: str,
        request: McpServerCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> McpServerRunResponse:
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

        run_id = f"mcp-{uuid.uuid4().hex[:12]}"
        payload = {
            "server_name": request.server_name,
            "notebook_id": request.notebook_id,
            "allowed_scopes": sorted(
                {s.strip() for s in request.allowed_scopes if s and s.strip()}
            ),
            "description": request.description,
            "tool_count": len(MCP_TOOL_REGISTRY),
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
            audit_checksum=sha256_hex(payload_json),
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
        self.spans.emit("r41_f73.create_server", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_servers(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> McpServerListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return McpServerListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_server(self, *, tenant_id: str, run_id: str) -> McpServerRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"MCP server '{run_id}' not found.")
        return self._to_response(rec)

    async def update_server(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: McpServerUpdateRequest,
    ) -> McpServerRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"MCP server '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.server_name is not None:
            payload["server_name"] = request.server_name
        if request.allowed_scopes is not None:
            payload["allowed_scopes"] = sorted(
                {s.strip() for s in request.allowed_scopes if s and s.strip()}
            )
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

    async def delete_server(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"MCP server '{run_id}' not found.")
        return True

    async def invoke_tool(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: McpToolInvokeRequest,
    ) -> McpToolInvokeResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"MCP server '{run_id}' not found.")
        result = invoke_scoped_mcp_tool(
            run_id=run_id,
            tenant_id=tenant_id,
            tool_name=request.tool_name,
            arguments=request.arguments,
            granted_scopes=request.granted_scopes,
        )
        return McpToolInvokeResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"MCP server '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.research_mcp_server.ready",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[ResearchMcpServerService] = None


def get_research_mcp_server_service() -> ResearchMcpServerService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = ResearchMcpServerService()
    return _service_singleton
