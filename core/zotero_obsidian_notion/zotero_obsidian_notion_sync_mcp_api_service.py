"""Execution service for R41-F08 (Zotero/Obsidian/Notion Sync & MCP API)."""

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
from core.zotero_obsidian_notion.zotero_obsidian_notion_sync_mcp_api_adapter import (
    KnowledgeSyncRepository,
    compile_isolate_manifest,
    validate_endpoint_url,
)
from core.zotero_obsidian_notion.zotero_obsidian_notion_sync_mcp_api_schema import (
    CANONICAL_ROUTE,
    EVENT_TYPE,
    FEATURE_ID,
    KnowledgeSyncCreateRequest,
    KnowledgeSyncListResponse,
    KnowledgeSyncRunResponse,
    KnowledgeSyncUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class KnowledgeSyncService:
    """Tenant-isolated deterministic knowledge sync & MCP orchestration service."""

    def __init__(self, repository: Optional[KnowledgeSyncRepository] = None) -> None:
        self.repository = repository or KnowledgeSyncRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> KnowledgeSyncRunResponse:
        payload = json.loads(record.payload_json)
        return KnowledgeSyncRunResponse(
            schema_version=SCHEMA_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            connector=str(payload.get("connector", "")),
            abi_version=str(payload.get("abi_version", "abi.v1")),
            granted_capabilities=[
                str(cap) for cap in payload.get("granted_capabilities", [])
            ],
            synced_item_count=int(payload.get("synced_item_count", 0)),
            isolate_manifest_digest=str(payload.get("isolate_manifest_digest", "")),
            endpoint_url=payload.get("endpoint_url"),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_sync(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: KnowledgeSyncCreateRequest,
    ) -> tuple[KnowledgeSyncRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        endpoint_url = validate_endpoint_url(request.endpoint_url)
        fingerprint = sha256_hex(canonical_json(request.model_dump()))

        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' was already used with a different payload."
                )
            elapsed = (time.perf_counter() - t0) * 1000.0
            return self._to_response(existing, replayed=True, latency_ms=elapsed), True

        granted_capabilities, synced_item_count, isolate_manifest_digest = (
            compile_isolate_manifest(
                connector=request.connector,
                abi_version=request.abi_version,
                capabilities=[str(cap) for cap in request.capabilities],
                cpu_quota_ms=request.cpu_quota_ms,
                memory_quota_mb=request.memory_quota_mb,
                items=request.items,
            )
        )

        run_id = f"f08-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "connector": request.connector,
            "abi_version": request.abi_version,
            "granted_capabilities": granted_capabilities,
            "cpu_quota_ms": request.cpu_quota_ms,
            "memory_quota_mb": request.memory_quota_mb,
            "items": [item.model_dump() for item in request.items],
            "synced_item_count": synced_item_count,
            "isolate_manifest_digest": isolate_manifest_digest,
            "endpoint_url": endpoint_url,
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
            units=max(1, synced_item_count),
            idempotency_key=clean_key,
        )
        elapsed = (time.perf_counter() - t0) * 1000.0
        return self._to_response(saved, replayed=False, latency_ms=elapsed), False

    async def get_sync(
        self, *, tenant_id: str, run_id: str
    ) -> KnowledgeSyncRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Knowledge sync run '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_syncs(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> KnowledgeSyncListResponse:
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
        return KnowledgeSyncListResponse(
            schema_version=SCHEMA_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_sync(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: KnowledgeSyncUpdateRequest,
    ) -> KnowledgeSyncRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Knowledge sync run '{run_id}' not found.")
        payload: dict[str, Any] = json.loads(existing.payload_json)
        if request.items is not None:
            granted_capabilities, synced_item_count, isolate_manifest_digest = (
                compile_isolate_manifest(
                    connector=str(payload.get("connector", "")),
                    abi_version=str(payload.get("abi_version", "abi.v1")),
                    capabilities=[
                        str(cap) for cap in payload.get("granted_capabilities", [])
                    ],
                    cpu_quota_ms=int(payload.get("cpu_quota_ms", 500)),
                    memory_quota_mb=int(payload.get("memory_quota_mb", 128)),
                    items=request.items,
                )
            )
            payload["granted_capabilities"] = granted_capabilities
            payload["synced_item_count"] = synced_item_count
            payload["isolate_manifest_digest"] = isolate_manifest_digest
            payload["items"] = [item.model_dump() for item in request.items]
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

    async def delete_sync(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": SCHEMA_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_sync(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "isolate.compiled",
                {
                    "connector": run.connector,
                    "abi_version": run.abi_version,
                    "granted_capabilities": run.granted_capabilities,
                    "isolate_manifest_digest": run.isolate_manifest_digest,
                },
            ),
            (
                "items.synced",
                {
                    "synced_item_count": run.synced_item_count,
                    "endpoint_url": run.endpoint_url,
                },
            ),
            (
                "sync.completed",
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


_DEFAULT_SERVICE: Optional[KnowledgeSyncService] = None


def get_knowledge_sync_service() -> KnowledgeSyncService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = KnowledgeSyncService()
    return _DEFAULT_SERVICE
