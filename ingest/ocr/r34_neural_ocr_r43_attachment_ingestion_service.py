"""Execution service for R41-F30 (R34 Neural OCR & R43 Attachment Ingestion)."""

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
from ingest.ocr.r34_neural_ocr_r43_attachment_ingestion_adapter import (
    NeuralOcrIngestRepository,
    compute_mean_confidence,
    compute_ocr_digest,
    select_ocr_engine,
    synthesize_markdown_table,
    validate_attachment_url,
    validate_word_boxes,
)
from ingest.ocr.r34_neural_ocr_r43_attachment_ingestion_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    OcrJobCreateRequest,
    OcrJobListResponse,
    OcrJobRunResponse,
    OcrJobUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class NeuralOcrIngestService:
    """Tenant-isolated confidence-routed neural OCR & attachment ingestion service."""

    def __init__(self, repository: Optional[NeuralOcrIngestRepository] = None) -> None:
        self.repository = repository or NeuralOcrIngestRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> OcrJobRunResponse:
        p: dict[str, Any] = json.loads(record.payload_json)
        raw_url = p.get("attachment_url")
        return OcrJobRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            attachment_name=str(p.get("attachment_name", "")),
            mime_type=str(p.get("mime_type", "application/pdf")),
            page_count=int(p.get("page_count", 1)),
            attachment_url=str(raw_url) if raw_url is not None else None,
            selected_engine=str(p.get("selected_engine", "minicpm_v")),
            mean_confidence=float(p.get("mean_confidence", 0.0)),
            word_count=int(p.get("word_count", 0)),
            markdown_table=str(p.get("markdown_table", "")),
            ocr_digest_sha256=str(p.get("ocr_digest_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_job(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: OcrJobCreateRequest,
    ) -> tuple[OcrJobRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        validated_url: Optional[str] = None
        if request.attachment_url is not None:
            validated_url = validate_attachment_url(
                request.attachment_url, field_name="attachment_url"
            )
        validate_word_boxes(request.words)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier OCR ingestion job."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        mean_confidence = compute_mean_confidence(request.words)
        selected_engine = select_ocr_engine(request.words)
        markdown_table = synthesize_markdown_table(request.words, request.table_headers)
        word_count = len(request.words)
        ocr_digest = compute_ocr_digest(
            tenant_id=tenant_id,
            attachment_name=request.attachment_name,
            mime_type=request.mime_type,
            page_count=request.page_count,
            selected_engine=selected_engine,
            mean_confidence=mean_confidence,
            word_count=word_count,
            markdown_table=markdown_table,
            attachment_url=validated_url,
        )
        status: str = "extracted" if mean_confidence >= 0.78 else "needs_review"
        run_id = f"f30-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "attachment_name": request.attachment_name,
            "mime_type": request.mime_type,
            "page_count": request.page_count,
            "attachment_url": validated_url,
            "selected_engine": selected_engine,
            "mean_confidence": mean_confidence,
            "word_count": word_count,
            "markdown_table": markdown_table,
            "ocr_digest_sha256": ocr_digest,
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
            units=max(1, request.page_count),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_jobs(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> OcrJobListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return OcrJobListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_job(self, *, tenant_id: str, run_id: str) -> OcrJobRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"OCR ingestion job '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_job(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: OcrJobUpdateRequest,
    ) -> OcrJobRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"OCR ingestion job '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        if request.force_engine is not None:
            payload["selected_engine"] = request.force_engine

        raw_url = payload.get("attachment_url")
        attachment_url = str(raw_url) if raw_url is not None else None
        payload["ocr_digest_sha256"] = compute_ocr_digest(
            tenant_id=tenant_id,
            attachment_name=str(payload.get("attachment_name", "")),
            mime_type=str(payload.get("mime_type", "application/pdf")),
            page_count=int(payload.get("page_count", 1)),
            selected_engine=str(payload.get("selected_engine", "minicpm_v")),
            mean_confidence=float(payload.get("mean_confidence", 0.0)),
            word_count=int(payload.get("word_count", 0)),
            markdown_table=str(payload.get("markdown_table", "")),
            attachment_url=attachment_url,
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

    async def delete_job(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"OCR ingestion job '{run_id}' not found.")
        payload: dict[str, Any] = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "ocr.routed",
                {
                    "run_id": record.id,
                    "selected_engine": payload.get("selected_engine"),
                    "mean_confidence": payload.get("mean_confidence"),
                    "word_count": payload.get("word_count"),
                },
            ),
            (
                "ocr.ingested",
                {
                    "run_id": record.id,
                    "ocr_digest_sha256": payload.get("ocr_digest_sha256"),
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


_SERVICE_INSTANCE: Optional[NeuralOcrIngestService] = None


def get_neural_ocr_service() -> NeuralOcrIngestService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = NeuralOcrIngestService()
    return _SERVICE_INSTANCE


def reset_neural_ocr_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
