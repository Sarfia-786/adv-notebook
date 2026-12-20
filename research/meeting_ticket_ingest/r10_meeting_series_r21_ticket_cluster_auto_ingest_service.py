"""Execution service for R41-F55 (R10 Meeting-Series & R21 Ticket-Cluster Auto-Ingest)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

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
from research.meeting_ticket_ingest.r10_meeting_series_r21_ticket_cluster_auto_ingest_adapter import (
    MeetingTicketIngestRepository,
    process_ingest_items,
)
from research.meeting_ticket_ingest.r10_meeting_series_r21_ticket_cluster_auto_ingest_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    IngestBatchRequest,
    IngestSourceItem,
    MeetingTicketIngestCreateRequest,
    MeetingTicketIngestListResponse,
    MeetingTicketIngestRunResponse,
    MeetingTicketIngestUpdateRequest,
    ThemeCluster,
    TopicFilter,
)


class MeetingTicketIngestService:
    """Tenant-isolated R10 meeting-series & R21 ticket-cluster auto-ingest service."""

    def __init__(self, repository: MeetingTicketIngestRepository | None = None) -> None:
        self.repository = repository or MeetingTicketIngestRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> MeetingTicketIngestRunResponse:
        p: dict[str, Any] = json.loads(record.payload_json)
        items = [IngestSourceItem.model_validate(item) for item in p.get("items", [])]
        topic_filter = TopicFilter.model_validate(p.get("topic_filter", {}))
        clusters = [ThemeCluster.model_validate(c) for c in p.get("theme_clusters", [])]
        raw_categories = p.get("pii_categories_found", [])
        categories = [str(c) for c in raw_categories]
        return MeetingTicketIngestRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            pipeline_name=str(p.get("pipeline_name", "")),
            topic_filter=topic_filter,
            pii_scrub_enabled=bool(p.get("pii_scrub_enabled", True)),
            items=items,
            ingested_count=int(p.get("ingested_count", len(items))),
            filtered_out_count=int(p.get("filtered_out_count", 0)),
            tagged_ingest_rate_pct=float(p.get("tagged_ingest_rate_pct", 0.0)),
            pii_redactions_count=int(p.get("pii_redactions_count", 0)),
            pii_categories_found=categories,
            theme_clusters=clusters,
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_pipeline(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: MeetingTicketIngestCreateRequest,
    ) -> tuple[MeetingTicketIngestRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier ingest pipeline."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        processed = process_ingest_items(
            request.items,
            topic_filter=request.topic_filter,
            pii_scrub_enabled=request.pii_scrub_enabled,
        )
        ingested_items: list[IngestSourceItem] = processed["ingested_items"]
        theme_clusters: list[ThemeCluster] = processed["theme_clusters"]

        run_id = f"f55-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "pipeline_name": request.pipeline_name,
            "topic_filter": request.topic_filter.model_dump(),
            "pii_scrub_enabled": request.pii_scrub_enabled,
            "items": [item.model_dump() for item in ingested_items],
            "ingested_count": processed["ingested_count"],
            "filtered_out_count": processed["filtered_out_count"],
            "tagged_ingest_rate_pct": processed["tagged_ingest_rate_pct"],
            "pii_redactions_count": processed["pii_redactions_count"],
            "pii_categories_found": processed["pii_categories_found"],
            "theme_clusters": [c.model_dump() for c in theme_clusters],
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
            units=max(1, len(request.items)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_pipelines(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
    ) -> MeetingTicketIngestListResponse:
        bounded_limit = min(max(limit, 1), 200)
        bounded_offset = max(offset, 0)
        rows = await self.repository.list_by_tenant(
            tenant_id,
            limit=bounded_limit,
            offset=bounded_offset,
            status=status,
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return MeetingTicketIngestListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=total if total >= len(rows) else len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_pipeline(
        self, *, tenant_id: str, run_id: str
    ) -> MeetingTicketIngestRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Ingest pipeline '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_pipeline(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: MeetingTicketIngestUpdateRequest,
    ) -> MeetingTicketIngestRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Ingest pipeline '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        pipeline_name = (
            request.pipeline_name
            if request.pipeline_name is not None
            else str(payload.get("pipeline_name", ""))
        )
        topic_filter = (
            request.topic_filter
            if request.topic_filter is not None
            else TopicFilter.model_validate(payload.get("topic_filter", {}))
        )
        pii_scrub_enabled = (
            request.pii_scrub_enabled
            if request.pii_scrub_enabled is not None
            else bool(payload.get("pii_scrub_enabled", True))
        )
        existing_items = [
            IngestSourceItem.model_validate(item) for item in payload.get("items", [])
        ]

        processed = process_ingest_items(
            existing_items,
            topic_filter=topic_filter,
            pii_scrub_enabled=pii_scrub_enabled,
        )
        ingested_items: list[IngestSourceItem] = processed["ingested_items"]
        theme_clusters: list[ThemeCluster] = processed["theme_clusters"]

        prior_filtered = int(payload.get("filtered_out_count", 0))
        prior_redactions = int(payload.get("pii_redactions_count", 0))
        prior_cats = {str(c) for c in payload.get("pii_categories_found", [])}
        merged_cats = sorted(prior_cats | set(processed["pii_categories_found"]))

        total_seen = (
            processed["ingested_count"]
            + prior_filtered
            + processed["filtered_out_count"]
        )
        tagged_count = sum(
            1 for item in ingested_items if any(t.strip() for t in item.tags)
        )
        tagged_rate_pct = (
            round((tagged_count / total_seen) * 100.0, 2) if total_seen > 0 else 0.0
        )

        next_payload: dict[str, Any] = {
            "pipeline_name": pipeline_name,
            "topic_filter": topic_filter.model_dump(),
            "pii_scrub_enabled": pii_scrub_enabled,
            "items": [item.model_dump() for item in ingested_items],
            "ingested_count": processed["ingested_count"],
            "filtered_out_count": prior_filtered + processed["filtered_out_count"],
            "tagged_ingest_rate_pct": tagged_rate_pct,
            "pii_redactions_count": prior_redactions
            + processed["pii_redactions_count"],
            "pii_categories_found": merged_cats,
            "theme_clusters": [c.model_dump() for c in theme_clusters],
        }

        next_status: str = (
            request.status_override
            if request.status_override is not None
            else existing.status
        )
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

    async def ingest_batch(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: IngestBatchRequest,
    ) -> MeetingTicketIngestRunResponse:
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Ingest pipeline '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        topic_filter = TopicFilter.model_validate(payload.get("topic_filter", {}))
        pii_scrub_enabled = bool(payload.get("pii_scrub_enabled", True))
        existing_items = [
            IngestSourceItem.model_validate(item) for item in payload.get("items", [])
        ]

        # Process the incoming batch first so redaction & filter deltas are exact.
        batch_result = process_ingest_items(
            request.items,
            topic_filter=topic_filter,
            pii_scrub_enabled=pii_scrub_enabled,
        )
        combined_items = existing_items + list(batch_result["ingested_items"])

        # Re-run topic filter + theme clustering rollup across all retained items.
        rollup = process_ingest_items(
            combined_items,
            topic_filter=topic_filter,
            pii_scrub_enabled=pii_scrub_enabled,
        )
        final_items: list[IngestSourceItem] = rollup["ingested_items"]
        theme_clusters: list[ThemeCluster] = rollup["theme_clusters"]

        prior_filtered = int(payload.get("filtered_out_count", 0))
        prior_redactions = int(payload.get("pii_redactions_count", 0))
        prior_cats = {str(c) for c in payload.get("pii_categories_found", [])}
        merged_cats = sorted(
            prior_cats
            | set(batch_result["pii_categories_found"])
            | set(rollup["pii_categories_found"])
        )
        total_filtered = (
            prior_filtered
            + int(batch_result["filtered_out_count"])
            + int(rollup["filtered_out_count"])
        )
        total_seen = len(final_items) + total_filtered
        tagged_count = sum(
            1 for item in final_items if any(t.strip() for t in item.tags)
        )
        tagged_rate_pct = (
            round((tagged_count / total_seen) * 100.0, 2) if total_seen > 0 else 0.0
        )

        next_payload: dict[str, Any] = {
            "pipeline_name": str(payload.get("pipeline_name", "")),
            "topic_filter": topic_filter.model_dump(),
            "pii_scrub_enabled": pii_scrub_enabled,
            "items": [item.model_dump() for item in final_items],
            "ingested_count": len(final_items),
            "filtered_out_count": total_filtered,
            "tagged_ingest_rate_pct": tagged_rate_pct,
            "pii_redactions_count": (
                prior_redactions
                + int(batch_result["pii_redactions_count"])
                + int(rollup["pii_redactions_count"])
            ),
            "pii_categories_found": merged_cats,
            "theme_clusters": [c.model_dump() for c in theme_clusters],
        }
        payload_json = canonical_json(next_payload)
        next_checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=existing.status,
            version=existing.version + 1,
            payload_json=payload_json,
            previous_checksum=existing.audit_checksum,
        )
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=existing.status,
            payload_json=payload_json,
            audit_checksum=next_checksum,
        )
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=run_id,
            units=max(1, len(request.items)),
            idempotency_key=f"{run_id}:batch:v{updated.version}",
        )
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def delete_pipeline(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            "otel_buffered_spans": self.repository.otel_buffer.count,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Ingest pipeline '{run_id}' not found.")
        payload: dict[str, Any] = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "meeting_ticket_ingest.scrubbed",
                {
                    "run_id": record.id,
                    "pii_scrub_enabled": payload.get("pii_scrub_enabled"),
                    "pii_redactions_count": payload.get("pii_redactions_count"),
                    "pii_categories_found": payload.get("pii_categories_found"),
                },
            ),
            (
                "meeting_ticket_ingest.filtered",
                {
                    "run_id": record.id,
                    "ingested_count": payload.get("ingested_count"),
                    "filtered_out_count": payload.get("filtered_out_count"),
                    "tagged_ingest_rate_pct": payload.get("tagged_ingest_rate_pct"),
                },
            ),
            (
                "meeting_ticket_ingest.clustered",
                {
                    "run_id": record.id,
                    "status": record.status,
                    "theme_cluster_count": len(payload.get("theme_clusters", [])),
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


_SERVICE_INSTANCE: MeetingTicketIngestService | None = None


def get_meeting_ticket_ingest_service() -> MeetingTicketIngestService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = MeetingTicketIngestService()
    return _SERVICE_INSTANCE


def reset_meeting_ticket_ingest_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
