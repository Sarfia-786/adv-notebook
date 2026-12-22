"""Execution service for R41-F32 (Sandboxed Plugin & Marketplace Hook Runtime)."""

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
from plugins.runtime.sandboxed_plugin_marketplace_hook_runtime_adapter import (
    PluginRuntimeRepository,
    sign_plugin_manifest,
    validate_sandbox_capabilities,
)
from plugins.runtime.sandboxed_plugin_marketplace_hook_runtime_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    PluginRuntimeCreateRequest,
    PluginRuntimeListResponse,
    PluginRuntimeRunResponse,
    PluginRuntimeUpdateRequest,
)


class PluginRuntimeService:
    """Tenant-isolated capability-sandboxed plugin & marketplace hook runtime."""

    def __init__(self, repository: Optional[PluginRuntimeRepository] = None) -> None:
        self.repository = repository or PluginRuntimeRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> PluginRuntimeRunResponse:
        p = json.loads(record.payload_json)
        cold_ms = float(p.get("cold_start_ms", 12.5))
        return PluginRuntimeRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            plugin_id=str(p.get("plugin_id", "")),
            plugin_version=str(p.get("plugin_version", "")),
            hook_event=str(p.get("hook_event", "on_export")),
            granted_capabilities=[str(c) for c in p.get("granted_capabilities", [])],
            cold_start_ms=cold_ms,
            cold_start_sla_met=cold_ms < 20.0,
            manifest_signature_sha256=str(p.get("manifest_signature_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def install_plugin(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: PluginRuntimeCreateRequest,
    ) -> tuple[PluginRuntimeRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        granted = validate_sandbox_capabilities(request.capabilities)
        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier plugin install."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        sig = sign_plugin_manifest(
            tenant_id=tenant_id,
            plugin_id=request.plugin_id,
            plugin_version=request.plugin_version,
            hook_event=request.hook_event,
            capabilities=granted,
        )
        run_id = f"f32-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "plugin_id": request.plugin_id,
            "plugin_version": request.plugin_version,
            "hook_event": request.hook_event,
            "granted_capabilities": granted,
            "cold_start_ms": request.cold_start_ms,
            "manifest_signature_sha256": sig,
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
            units=1,
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_plugins(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> PluginRuntimeListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return PluginRuntimeListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_plugin(
        self, *, tenant_id: str, run_id: str
    ) -> PluginRuntimeRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Plugin installation '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_plugin(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PluginRuntimeUpdateRequest,
    ) -> PluginRuntimeRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Plugin installation '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.capabilities is not None:
            granted = validate_sandbox_capabilities(request.capabilities)
            payload["granted_capabilities"] = granted
            payload["manifest_signature_sha256"] = sign_plugin_manifest(
                tenant_id=tenant_id,
                plugin_id=str(payload.get("plugin_id", "")),
                plugin_version=str(payload.get("plugin_version", "")),
                hook_event=str(payload.get("hook_event", "on_export")),
                capabilities=granted,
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

    async def delete_plugin(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Plugin installation '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "sandbox.verified",
                {
                    "run_id": record.id,
                    "plugin_id": payload.get("plugin_id"),
                    "granted_capabilities": payload.get("granted_capabilities"),
                },
            ),
            (
                "hook.mounted",
                {
                    "run_id": record.id,
                    "status": record.status,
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


_SERVICE_INSTANCE: Optional[PluginRuntimeService] = None


def get_plugin_runtime_service() -> PluginRuntimeService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = PluginRuntimeService()
    return _SERVICE_INSTANCE


def reset_plugin_runtime_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
