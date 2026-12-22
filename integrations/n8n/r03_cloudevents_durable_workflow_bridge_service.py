"""Execution service for R41-F13 (R03 CloudEvents & Durable Workflow Bridge)."""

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
from integrations.n8n.r03_cloudevents_durable_workflow_bridge_adapter import (
    WorkflowBridgeRepository,
    build_outbox_entries,
    validate_webhook_target,
)
from integrations.n8n.r03_cloudevents_durable_workflow_bridge_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    WorkflowBridgeCreateRequest,
    WorkflowBridgeListResponse,
    WorkflowBridgeRunResponse,
    WorkflowBridgeUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class WorkflowBridgeService:
    """Tenant-isolated CloudEvents outbox & durable workflow bridge service."""

    def __init__(self, repository: Optional[WorkflowBridgeRepository] = None) -> None:
        self.repository = repository or WorkflowBridgeRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> WorkflowBridgeRunResponse:
        payload: dict[str, Any] = json.loads(record.payload_json)
        raw_target = payload.get("target_webhook_url")
        target_webhook_url = str(raw_target) if raw_target is not None else None
        return WorkflowBridgeRunResponse(
            schema_version=str(payload.get("schema_version", CONTRACT_VERSION)),
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            workflow_id=str(payload.get("workflow_id", "")),
            outbox_event_count=int(payload.get("outbox_event_count", 0)),
            acknowledged_count=int(payload.get("acknowledged_count", 0)),
            outbox_digest=str(payload.get("outbox_digest", "")),
            target_webhook_url=target_webhook_url,
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_bridge(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: WorkflowBridgeCreateRequest,
    ) -> tuple[WorkflowBridgeRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        validated_url = validate_webhook_target(request.target_webhook_url)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier workflow bridge payload."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        entries, outbox_digest = build_outbox_entries(
            request.workflow_id, request.events
        )
        run_id = f"r03-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        initial_status = "enqueued"
        payload_obj: dict[str, Any] = {
            "schema_version": request.schema_version,
            "workflow_id": request.workflow_id,
            "target_webhook_url": validated_url,
            "outbox_entries": entries,
            "outbox_event_count": len(entries),
            "acknowledged_event_ids": [],
            "acknowledged_count": 0,
            "outbox_digest": outbox_digest,
            "metadata": request.metadata,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=initial_status,
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status=initial_status,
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
            units=max(1, len(entries)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                saved,
                replayed=False,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            ),
            False,
        )

    async def get_bridge(
        self, *, tenant_id: str, run_id: str
    ) -> WorkflowBridgeRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Workflow bridge run '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_bridges(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> WorkflowBridgeListResponse:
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
        return WorkflowBridgeListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_bridge(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: WorkflowBridgeUpdateRequest,
    ) -> WorkflowBridgeRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Workflow bridge run '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        raw_entries = payload.get("outbox_entries", [])
        entries: list[dict[str, Any]] = [
            dict(entry) for entry in raw_entries if isinstance(entry, dict)
        ]
        valid_ids = {str(entry.get("event_id", "")) for entry in entries}
        ack_set: set[str] = {
            str(eid) for eid in payload.get("acknowledged_event_ids", [])
        }
        for event_id in request.acknowledge_event_ids:
            if event_id in valid_ids:
                ack_set.add(event_id)

        for entry in entries:
            if str(entry.get("event_id", "")) in ack_set:
                entry["acknowledged"] = True
                entry["status"] = "dispatched"

        workflow_id = str(payload.get("workflow_id", ""))
        payload["outbox_entries"] = entries
        payload["outbox_event_count"] = len(entries)
        payload["acknowledged_event_ids"] = sorted(ack_set)
        payload["acknowledged_count"] = len(ack_set)
        payload["outbox_digest"] = sha256_hex(
            canonical_json({"workflow_id": workflow_id, "entries": entries})
        )

        next_status: str
        if request.status_override is not None:
            next_status = request.status_override
        elif entries and len(ack_set) >= len(entries):
            next_status = "dispatched"
        else:
            next_status = existing.status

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

    async def delete_bridge(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_bridge(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "outbox.enqueued",
                {
                    "workflow_id": run.workflow_id,
                    "outbox_event_count": run.outbox_event_count,
                    "outbox_digest": run.outbox_digest,
                },
            ),
            (
                "outbox.acknowledged",
                {
                    "acknowledged_count": run.acknowledged_count,
                    "target_webhook_url": run.target_webhook_url,
                },
            ),
            (
                "bridge.synced",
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


_DEFAULT_SERVICE: Optional[WorkflowBridgeService] = None


def get_workflow_bridge_service() -> WorkflowBridgeService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = WorkflowBridgeService()
    return _DEFAULT_SERVICE
