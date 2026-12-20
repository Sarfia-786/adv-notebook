"""Execution service for R41-F12 (Typed MCP Server & Tool-Schema Contract)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional, Union, overload

from api.mcp.typed_mcp_server_tool_schema_contract_adapter import (
    McpGatewayRepository,
    validate_and_authorize_mcp_invocation,
    validate_mcp_invocation,
)
from api.mcp.typed_mcp_server_tool_schema_contract_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    McpInvocationCreateRequest,
    McpInvocationListResponse,
    McpInvocationRunResponse,
    McpInvocationUpdateRequest,
    McpToolInvokeRequest,
    McpToolInvokeResponse,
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


class McpGatewayService:
    """Tenant-isolated typed MCP tool invocation & HITL approval state machine."""

    def __init__(self, repository: Optional[McpGatewayRepository] = None) -> None:
        self.repository = repository or McpGatewayRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> McpInvocationRunResponse:
        p = json.loads(record.payload_json)
        return McpInvocationRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            tool_name=str(p.get("tool_name", "")),
            required_capability=str(p.get("required_capability", "")),
            capability_verified=bool(p.get("capability_verified", False)),
            approval_state=str(p.get("approval_state", "auto_approved")),
            schema_digest=str(p.get("schema_digest", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    @overload
    async def invoke_tool(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: McpInvocationCreateRequest,
    ) -> tuple[McpInvocationRunResponse, bool]: ...

    @overload
    async def invoke_tool(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: McpToolInvokeRequest,
    ) -> McpToolInvokeResponse: ...

    async def invoke_tool(
        self,
        *,
        tenant_id: str,
        request: Union[McpInvocationCreateRequest, McpToolInvokeRequest],
        idempotency_key: Optional[str] = None,
        run_id: Optional[str] = None,
    ) -> Union[tuple[McpInvocationRunResponse, bool], McpToolInvokeResponse]:
        if isinstance(request, McpToolInvokeRequest):
            if not run_id:
                raise InvalidInputError("run_id is required for McpToolInvokeRequest.")
            existing_run = await self.repository.get_by_id(tenant_id, run_id)
            if existing_run is None:
                raise NotFoundError(f"MCP invocation '{run_id}' not found.")
            decision = validate_and_authorize_mcp_invocation(
                tool_name=request.tool_name,
                arguments=request.arguments,
                json_schema=request.json_schema,
                granted_capabilities=request.granted_capabilities,
                required_capabilities=request.required_capabilities,
                requires_hitl=request.requires_hitl,
                hitl_approved=request.hitl_approved,
            )
            return McpToolInvokeResponse(
                run_id=run_id,
                tenant_id=tenant_id,
                tool_name=str(decision["tool_name"]),
                allowed=bool(decision["allowed"]),
                status=str(decision["status"]),
                validation_errors=list(decision["validation_errors"]),
                missing_capabilities=list(decision["missing_capabilities"]),
                invocation_sha256=str(decision["invocation_sha256"]),
            )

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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier MCP invocation."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        cap_ok, schema_digest = validate_mcp_invocation(
            tool_name=request.tool_name,
            tool_schema=request.tool_schema,
            arguments=request.arguments,
            required_capability=request.required_capability,
            granted_capabilities=request.granted_capabilities,
        )
        approval_state = (
            "pending_approval" if request.requires_human_approval else "auto_approved"
        )
        status = "awaiting_approval" if request.requires_human_approval else "executed"
        new_run_id = f"mcp-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "tool_name": request.tool_name,
            "required_capability": request.required_capability,
            "capability_verified": cap_ok,
            "approval_state": approval_state,
            "schema_digest": schema_digest,
            "arguments": request.arguments,
            "metadata": request.metadata,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=new_run_id,
            status=status,
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        saved = await self.repository.create(
            PersistedFeatureRecord(
                id=new_run_id,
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
        )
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

    async def get_invocation(
        self, *, tenant_id: str, run_id: str
    ) -> McpInvocationRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"MCP invocation '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_invocations(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> McpInvocationListResponse:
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
        return McpInvocationListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def decide_approval(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: McpInvocationUpdateRequest,
    ) -> McpInvocationRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"MCP invocation '{run_id}' not found.")
        p = json.loads(existing.payload_json)
        p["approval_state"] = request.approval_decision
        if request.reviewer_note:
            p["reviewer_note"] = request.reviewer_note
        next_status = (
            "executed" if request.approval_decision == "approved" else "rejected"
        )
        payload_json = canonical_json(p)
        checksum = compute_audit_checksum(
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
            audit_checksum=checksum,
        )
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def delete_invocation(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_invocation(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "schema.validated",
                {"tool_name": run.tool_name, "schema_digest": run.schema_digest},
            ),
            (
                "capability.checked",
                {
                    "required_capability": run.required_capability,
                    "verified": run.capability_verified,
                },
            ),
            (
                "invocation.state",
                {
                    "status": run.status,
                    "approval_state": run.approval_state,
                    "version": run.version,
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


_DEFAULT_SERVICE: Optional[McpGatewayService] = None


def get_mcp_gateway_service() -> McpGatewayService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = McpGatewayService()
    return _DEFAULT_SERVICE
