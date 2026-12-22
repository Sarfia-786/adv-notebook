"""Execution service for R41-F46 (Video/Audio Source Timestamp Citations)."""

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
from research.media_timestamps.video_audio_source_timestamp_citations_adapter import (
    MediaTimestampRepository,
    sign_media_proxy_token,
    validate_timestamp_span,
)
from research.media_timestamps.video_audio_source_timestamp_citations_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    MediaTimestampCreateRequest,
    MediaTimestampListResponse,
    MediaTimestampRunResponse,
    MediaTimestampUpdateRequest,
)


class MediaTimestampService:
    """Tenant-isolated video/audio quote-jump timestamp citation service."""

    def __init__(self, repository: Optional[MediaTimestampRepository] = None) -> None:
        self.repository = repository or MediaTimestampRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> MediaTimestampRunResponse:
        p = json.loads(record.payload_json)
        seek_ms = float(p.get("seek_latency_ms", 145.0))
        return MediaTimestampRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            media_id=str(p.get("media_id", "")),
            media_duration_ms=int(p.get("media_duration_ms", 0)),
            quote_text=str(p.get("quote_text", "")),
            start_ms=int(p.get("start_ms", 0)),
            end_ms=int(p.get("end_ms", 1)),
            seek_latency_ms=seek_ms,
            seek_sla_met=seek_ms < 300.0,
            signed_proxy_token=str(p.get("signed_proxy_token", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_citation(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: MediaTimestampCreateRequest,
    ) -> tuple[MediaTimestampRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        validate_timestamp_span(
            start_ms=request.start_ms,
            end_ms=request.end_ms,
            media_duration_ms=request.media_duration_ms,
        )
        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier timestamp citation."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        proxy_token = sign_media_proxy_token(
            tenant_id=tenant_id,
            media_id=request.media_id,
            start_ms=request.start_ms,
            end_ms=request.end_ms,
        )
        run_id = f"f46-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "media_id": request.media_id,
            "media_duration_ms": request.media_duration_ms,
            "quote_text": request.quote_text,
            "start_ms": request.start_ms,
            "end_ms": request.end_ms,
            "seek_latency_ms": request.seek_latency_ms,
            "signed_proxy_token": proxy_token,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="indexed",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="indexed",
            payload_json=payload_json,
            audit_checksum=checksum,
            version=1,
            deleted_at=None,
            created_at=now,
            updated_at=now,
        )
        await self.repository.create(record)
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id, run_id=run_id, units=1, idempotency_key=clean_key
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_citations(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> MediaTimestampListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return MediaTimestampListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_citation(
        self, *, tenant_id: str, run_id: str
    ) -> MediaTimestampRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Media timestamp citation '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_citation(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: MediaTimestampUpdateRequest,
    ) -> MediaTimestampRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Media timestamp citation '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        new_start = (
            request.start_ms
            if request.start_ms is not None
            else int(payload.get("start_ms", 0))
        )
        new_end = (
            request.end_ms
            if request.end_ms is not None
            else int(payload.get("end_ms", 1))
        )
        validate_timestamp_span(
            start_ms=new_start,
            end_ms=new_end,
            media_duration_ms=int(payload.get("media_duration_ms", 1)),
        )
        payload["start_ms"] = new_start
        payload["end_ms"] = new_end
        payload["signed_proxy_token"] = sign_media_proxy_token(
            tenant_id=tenant_id,
            media_id=str(payload.get("media_id", "")),
            start_ms=new_start,
            end_ms=new_end,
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

    async def delete_citation(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Media timestamp citation '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "media.timestamp_anchored",
                {
                    "run_id": record.id,
                    "start_ms": payload.get("start_ms"),
                    "end_ms": payload.get("end_ms"),
                },
            ),
            (
                "media.proxy_signed",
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


_SERVICE_INSTANCE: Optional[MediaTimestampService] = None


def get_media_timestamp_service() -> MediaTimestampService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = MediaTimestampService()
    return _SERVICE_INSTANCE


def reset_media_timestamp_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
