"""Execution service for R41-F54 (Live Auto-Syncing Source Connectors)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional, cast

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
from research.live_connectors.live_auto_syncing_source_connectors_adapter import (
    LiveConnectorsRepository,
    build_known_items_map,
    compute_incremental_diff,
    compute_manifest_sha256,
    validate_connector_source_url,
    validate_cron_expression,
)
from research.live_connectors.live_auto_syncing_source_connectors_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    DELTA_SYNC_SLA_SECONDS,
    EVENT_TYPE,
    FEATURE_ID,
    ConnectorCreateRequest,
    ConnectorListResponse,
    ConnectorRunResponse,
    ConnectorSyncRequest,
    ConnectorType,
    ConnectorUpdateRequest,
    KnownItemMeta,
    SyncDiffResult,
)


class LiveConnectorsService:
    """Tenant-isolated service for live auto-syncing source connectors."""

    def __init__(self, repository: Optional[LiveConnectorsRepository] = None) -> None:
        self.repository = repository or LiveConnectorsRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> ConnectorRunResponse:
        p: dict[str, Any] = json.loads(record.payload_json)
        raw_known = p.get("known_items", {})
        known_items: dict[str, KnownItemMeta] = {}
        if isinstance(raw_known, dict):
            for ext_id, meta in raw_known.items():
                if isinstance(meta, dict):
                    known_items[str(ext_id)] = KnownItemMeta.model_validate(meta)

        raw_last_diff = p.get("last_diff")
        last_diff = (
            SyncDiffResult.model_validate(raw_last_diff)
            if isinstance(raw_last_diff, dict)
            else SyncDiffResult()
        )
        connector_type = cast(ConnectorType, str(p.get("connector_type", "rss_atom")))

        return ConnectorRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            connector_name=str(p.get("connector_name", "")),
            connector_type=connector_type,
            source_url=str(p.get("source_url", "")),
            sync_interval_minutes=int(p.get("sync_interval_minutes", 60)),
            cron_expression=(
                str(p["cron_expression"])
                if p.get("cron_expression") is not None
                else None
            ),
            collection_etag=(
                str(p["collection_etag"])
                if p.get("collection_etag") is not None
                else None
            ),
            known_items=known_items,
            known_item_count=len(known_items),
            added_count=int(p.get("added_count", last_diff.added_count)),
            modified_count=int(p.get("modified_count", last_diff.modified_count)),
            unchanged_count=int(p.get("unchanged_count", last_diff.unchanged_count)),
            deleted_count=int(p.get("deleted_count", last_diff.deleted_count)),
            etag_304_skipped=int(p.get("etag_304_skipped", last_diff.etag_304_skipped)),
            last_diff=last_diff,
            delta_sync_sla_met=bool(
                p.get("delta_sync_sla_met", last_diff.delta_sync_sla_met)
            ),
            sync_count=int(p.get("sync_count", 1)),
            manifest_sha256=str(p.get("manifest_sha256", "")),
            last_synced_at=str(p.get("last_synced_at", record.updated_at)),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_connector(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: ConnectorCreateRequest,
    ) -> tuple[ConnectorRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        validated_url = await validate_connector_source_url(
            request.source_url, request.connector_type
        )
        validated_cron = validate_cron_expression(request.cron_expression)
        known_items = build_known_items_map(request.items)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier connector."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        sync_duration_sec = round(max(0.0, time.perf_counter() - t0), 6)
        added_ids = sorted(known_items.keys())
        initial_diff = SyncDiffResult(
            added_ids=added_ids,
            modified_ids=[],
            unchanged_ids=[],
            deleted_ids=[],
            added_count=len(added_ids),
            modified_count=0,
            unchanged_count=0,
            deleted_count=0,
            etag_304_skipped=0,
            simulated_etag_304=False,
            sync_duration_sec=sync_duration_sec,
            delta_sync_sla_met=sync_duration_sec < DELTA_SYNC_SLA_SECONDS,
        )
        manifest_sha = compute_manifest_sha256(known_items)
        run_id = f"f54-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        collection_etag = (
            request.collection_etag.strip()
            if request.collection_etag and request.collection_etag.strip()
            else None
        )
        payload_obj: dict[str, Any] = {
            "connector_name": request.connector_name.strip(),
            "connector_type": request.connector_type,
            "source_url": validated_url,
            "sync_interval_minutes": request.sync_interval_minutes,
            "cron_expression": validated_cron,
            "collection_etag": collection_etag,
            "known_items": known_items,
            "added_count": initial_diff.added_count,
            "modified_count": 0,
            "unchanged_count": 0,
            "deleted_count": 0,
            "etag_304_skipped": 0,
            "last_diff": initial_diff.model_dump(),
            "delta_sync_sla_met": initial_diff.delta_sync_sla_met,
            "sync_count": 1,
            "manifest_sha256": manifest_sha,
            "last_synced_at": now,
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
            units=max(1, len(known_items)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record,
                replayed=False,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            ),
            False,
        )

    async def list_connectors(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> ConnectorListResponse:
        bounded_limit = min(max(limit, 1), 200)
        bounded_offset = max(offset, 0)
        clean_status = status.strip().lower() if status and status.strip() else None
        rows = await self.repository.list_by_tenant(
            tenant_id,
            limit=bounded_limit,
            offset=bounded_offset,
            status=clean_status,
        )
        total = await self.repository.count_by_tenant(tenant_id, status=clean_status)
        return ConnectorListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=max(total, len(rows)),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_connector(
        self, *, tenant_id: str, run_id: str
    ) -> ConnectorRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Live connector '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_connector(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: ConnectorUpdateRequest,
    ) -> ConnectorRunResponse:
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Live connector '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        connector_type = str(payload.get("connector_type", "rss_atom"))

        if request.connector_name is not None:
            payload["connector_name"] = request.connector_name.strip()
        if request.source_url is not None:
            payload["source_url"] = await validate_connector_source_url(
                request.source_url, connector_type
            )
        if request.sync_interval_minutes is not None:
            payload["sync_interval_minutes"] = request.sync_interval_minutes
        if request.cron_expression is not None:
            payload["cron_expression"] = validate_cron_expression(
                request.cron_expression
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

    async def sync_connector(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: ConnectorSyncRequest,
    ) -> ConnectorRunResponse:
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Live connector '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        previous_known_raw = payload.get("known_items", {})
        previous_known: dict[str, dict[str, Any]] = (
            {
                str(k): dict(v)
                for k, v in previous_known_raw.items()
                if isinstance(v, dict)
            }
            if isinstance(previous_known_raw, dict)
            else {}
        )
        previous_etag = (
            str(payload["collection_etag"])
            if payload.get("collection_etag") is not None
            else None
        )
        incoming_etag = (
            request.collection_etag.strip()
            if request.collection_etag and request.collection_etag.strip()
            else None
        )

        sync_elapsed = time.perf_counter() - t0
        next_known, diff = compute_incremental_diff(
            previous_known,
            request.items,
            simulated_etag_304=request.simulated_etag_304,
            previous_collection_etag=previous_etag,
            incoming_collection_etag=incoming_etag,
            sync_duration_sec=sync_elapsed,
        )
        now = utc_now_iso()
        payload["known_items"] = next_known
        payload["collection_etag"] = (
            incoming_etag if incoming_etag is not None else previous_etag
        )
        payload["added_count"] = diff.added_count
        payload["modified_count"] = diff.modified_count
        payload["unchanged_count"] = diff.unchanged_count
        payload["deleted_count"] = diff.deleted_count
        payload["etag_304_skipped"] = diff.etag_304_skipped
        payload["last_diff"] = diff.model_dump()
        payload["delta_sync_sla_met"] = diff.delta_sync_sla_met
        payload["sync_count"] = int(payload.get("sync_count", 1)) + 1
        payload["manifest_sha256"] = compute_manifest_sha256(next_known)
        payload["last_synced_at"] = now

        next_status = existing.status
        next_version = existing.version + 1
        payload_json = canonical_json(payload)
        next_checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=next_status,
            version=next_version,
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
        changed_units = diff.added_count + diff.modified_count
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=run_id,
            units=max(1, changed_units),
            idempotency_key=f"{run_id}:sync:v{updated.version}",
        )
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def delete_connector(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "deleted": True,
            "id": run_id,
            "tenant_id": tenant_id,
            "usage_refunded": False,
        }

    async def probe_health(self, tenant_id: str) -> dict[str, Any]:
        probe = await self.repository.probe_healthz(tenant_id)
        return {
            "feature_id": FEATURE_ID,
            "schema_version": CONTRACT_VERSION,
            "status": "degraded" if probe["degraded"] else "healthy",
            **probe,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Live connector '{run_id}' not found.")
        payload: dict[str, Any] = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "connector.validated",
                {
                    "run_id": record.id,
                    "connector_type": payload.get("connector_type"),
                    "source_url": payload.get("source_url"),
                    "sync_interval_minutes": payload.get("sync_interval_minutes"),
                },
            ),
            (
                "connector.synced",
                {
                    "run_id": record.id,
                    "status": record.status,
                    "version": record.version,
                    "added_count": payload.get("added_count", 0),
                    "modified_count": payload.get("modified_count", 0),
                    "unchanged_count": payload.get("unchanged_count", 0),
                    "deleted_count": payload.get("deleted_count", 0),
                    "etag_304_skipped": payload.get("etag_304_skipped", 0),
                    "delta_sync_sla_met": payload.get("delta_sync_sla_met", True),
                    "manifest_sha256": payload.get("manifest_sha256"),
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


_SERVICE_INSTANCE: Optional[LiveConnectorsService] = None


def get_live_connectors_service() -> LiveConnectorsService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = LiveConnectorsService()
    return _SERVICE_INSTANCE


def reset_live_connectors_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
