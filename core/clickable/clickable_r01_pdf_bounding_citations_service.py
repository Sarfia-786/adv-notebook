"""Service layer for R41-F04: Clickable R01 PDF Bounding Citations."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, AsyncIterator, Optional

from core.clickable.clickable_r01_pdf_bounding_citations_adapter import (
    PdfCitationRepository,
    calibrate_and_ground_spans,
    validate_callback_url,
)
from core.clickable.clickable_r01_pdf_bounding_citations_schema import (
    CANONICAL_ROUTE,
    ENTITY_TABLE,
    EVENT_TYPE,
    FEATURE_ID,
    GroundedCitationSpan,
    PdfCitationCreateRequest,
    PdfCitationListResponse,
    PdfCitationRunResponse,
    PdfCitationUpdateRequest,
)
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
from open_notebook.exceptions import (
    ConflictError,
    ExternalServiceError,
    InvalidInputError,
    NotFoundError,
)


def _require_tenant_id(tenant_id: str) -> str:
    cleaned = tenant_id.strip()
    if not cleaned:
        raise InvalidInputError("tenant_id must not be empty.")
    return cleaned


class PdfCitationService:
    """Orchestrates CRUD, verification locking, SSE streaming, and health for R41-F04."""

    def __init__(self, repository: Optional[PdfCitationRepository] = None) -> None:
        self.repo = repository or PdfCitationRepository()

    def _build_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> PdfCitationRunResponse:
        payload: dict[str, Any] = json.loads(record.payload_json)
        raw_citations = payload.get("citations", [])
        citations = [
            GroundedCitationSpan.model_validate(item) for item in raw_citations
        ]
        return PdfCitationRunResponse(
            schema_version=str(payload.get("schema_version", SCHEMA_VERSION)),
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            source_id=str(payload["source_id"]),
            document_sha256=str(payload["document_sha256"]),
            citations=citations,
            filtered_count=int(payload.get("filtered_count", 0)),
            webhook_url=payload.get("webhook_url"),
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_extraction(
        self,
        tenant_id: str,
        request: PdfCitationCreateRequest,
        *,
        idempotency_key: Optional[str] = None,
        allow_degraded_fallback: bool = False,
    ) -> PdfCitationRunResponse:
        tenant = _require_tenant_id(tenant_id)
        t0 = time.perf_counter()
        self.repo.rate_limiter.consume(tenant)

        validated_webhook = validate_callback_url(request.webhook_url)
        request_fingerprint = sha256_hex(
            canonical_json(request.model_dump(mode="json"))
        )
        idem_key = (
            idempotency_key.strip()
            if idempotency_key and idempotency_key.strip()
            else f"idem-{request_fingerprint[:24]}"
        )

        citations, filtered_count = calibrate_and_ground_spans(
            source_id=request.source_id,
            document_sha256=request.document_sha256,
            spans=request.spans,
            min_confidence=request.min_confidence,
        )

        run_id = f"r41f04-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload: dict[str, Any] = {
            "schema_version": request.schema_version,
            "source_id": request.source_id,
            "document_sha256": request.document_sha256,
            "citations": [c.model_dump() for c in citations],
            "filtered_count": filtered_count,
            "webhook_url": validated_webhook,
            "min_confidence": request.min_confidence,
        }
        payload_json = canonical_json(payload)

        try:
            existing = await self.repo.get_by_idempotency_key(tenant, idem_key)
            if existing is not None:
                if existing.request_fingerprint != request_fingerprint:
                    raise ConflictError(
                        f"Idempotency key '{idem_key}' already exists with a different request payload."
                    )
                latency_ms = (time.perf_counter() - t0) * 1000.0
                self.repo.otel_buffer.emit(
                    "r41_f04.create_extraction.replay",
                    {"tenant_id": tenant, "run_id": existing.id},
                    duration_ms=latency_ms,
                )
                return self._build_response(
                    existing,
                    replayed=True,
                    degraded=tenant in self.repo.degraded_tenants,
                    latency_ms=latency_ms,
                )

            status = "completed"
            audit_checksum = compute_audit_checksum(
                tenant_id=tenant,
                run_id=run_id,
                status=status,
                version=1,
                payload_json=payload_json,
                previous_checksum=GENESIS_CHECKSUM,
            )
            record = PersistedFeatureRecord(
                id=run_id,
                tenant_id=tenant,
                idempotency_key=idem_key,
                request_fingerprint=request_fingerprint,
                status=status,
                payload_json=payload_json,
                audit_checksum=audit_checksum,
                version=1,
                deleted_at=None,
                created_at=now,
                updated_at=now,
            )
            saved = await self.repo.create(record)
            await self.repo.record_immutable_usage(
                tenant_id=tenant,
                run_id=saved.id,
                units=len(request.spans),
                idempotency_key=idem_key,
            )
        except ExternalServiceError:
            if not allow_degraded_fallback:
                raise
            latency_ms = (time.perf_counter() - t0) * 1000.0
            degraded_checksum = compute_audit_checksum(
                tenant_id=tenant,
                run_id=run_id,
                status="degraded",
                version=1,
                payload_json=payload_json,
                previous_checksum=GENESIS_CHECKSUM,
            )
            self.repo.otel_buffer.emit(
                "r41_f04.create_extraction.degraded",
                {"tenant_id": tenant, "run_id": run_id},
                duration_ms=latency_ms,
                status="DEGRADED",
            )
            return PdfCitationRunResponse(
                schema_version=request.schema_version,
                id=run_id,
                tenant_id=tenant,
                idempotency_key=idem_key,
                status="degraded",
                version=1,
                audit_checksum=degraded_checksum,
                source_id=request.source_id,
                document_sha256=request.document_sha256,
                citations=citations,
                filtered_count=filtered_count,
                webhook_url=validated_webhook,
                replayed=False,
                degraded=True,
                latency_ms=round(latency_ms, 3),
                created_at=now,
                updated_at=now,
            )

        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repo.otel_buffer.emit(
            "r41_f04.create_extraction",
            {
                "tenant_id": tenant,
                "run_id": saved.id,
                "citations": len(citations),
                "filtered_count": filtered_count,
            },
            duration_ms=latency_ms,
        )
        return self._build_response(
            saved,
            replayed=False,
            degraded=tenant in self.repo.degraded_tenants,
            latency_ms=latency_ms,
        )

    async def get_extraction(
        self, tenant_id: str, run_id: str
    ) -> PdfCitationRunResponse:
        tenant = _require_tenant_id(tenant_id)
        t0 = time.perf_counter()
        self.repo.rate_limiter.consume(tenant)

        record = await self.repo.get_by_id(tenant, run_id)
        if record is None:
            raise NotFoundError(f"Citation extraction '{run_id}' not found.")

        latency_ms = (time.perf_counter() - t0) * 1000.0
        return self._build_response(
            record,
            replayed=False,
            degraded=tenant in self.repo.degraded_tenants,
            latency_ms=latency_ms,
        )

    async def list_extractions(
        self,
        tenant_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> PdfCitationListResponse:
        tenant = _require_tenant_id(tenant_id)
        if limit < 1 or limit > 200:
            raise InvalidInputError("limit must be between 1 and 200.")
        if offset < 0:
            raise InvalidInputError("offset must be non-negative.")

        t0 = time.perf_counter()
        self.repo.rate_limiter.consume(tenant)

        records = await self.repo.list_by_tenant(tenant, limit=limit, offset=offset)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        degraded = tenant in self.repo.degraded_tenants
        items = [
            self._build_response(
                record,
                replayed=False,
                degraded=degraded,
                latency_ms=latency_ms,
            )
            for record in records
        ]
        return PdfCitationListResponse(
            schema_version=SCHEMA_VERSION,
            tenant_id=tenant,
            items=items,
            total=len(items),
        )

    async def update_verification(
        self,
        tenant_id: str,
        run_id: str,
        request: PdfCitationUpdateRequest,
    ) -> PdfCitationRunResponse:
        tenant = _require_tenant_id(tenant_id)
        t0 = time.perf_counter()
        self.repo.rate_limiter.consume(tenant)

        existing = await self.repo.get_by_id(tenant, run_id)
        if existing is None:
            raise NotFoundError(f"Citation extraction '{run_id}' not found.")
        if existing.version != request.expected_version:
            raise ConflictError(
                f"Optimistic lock conflict on '{run_id}': "
                f"expected version {request.expected_version}, found {existing.version}."
            )

        payload: dict[str, Any] = json.loads(existing.payload_json)
        verified_ids = set(request.verified_span_ids)
        filtered_count = int(payload.get("filtered_count", 0))
        existing_spans = [
            GroundedCitationSpan.model_validate(item)
            for item in payload.get("citations", [])
        ]

        updated_spans: list[GroundedCitationSpan] = []
        for span in existing_spans:
            if (
                request.min_confidence is not None
                and span.calibrated_confidence < request.min_confidence
            ):
                filtered_count += 1
                continue
            is_verified = span.verified or (span.span_id in verified_ids)
            updated_spans.append(span.model_copy(update={"verified": is_verified}))

        payload["citations"] = [span.model_dump() for span in updated_spans]
        payload["filtered_count"] = filtered_count
        if request.min_confidence is not None:
            payload["min_confidence"] = request.min_confidence

        new_status = (
            "verified"
            if updated_spans and all(span.verified for span in updated_spans)
            else existing.status
        )
        new_payload_json = canonical_json(payload)
        next_version = existing.version + 1
        new_checksum = compute_audit_checksum(
            tenant_id=tenant,
            run_id=run_id,
            status=new_status,
            version=next_version,
            payload_json=new_payload_json,
            previous_checksum=existing.audit_checksum,
        )

        updated = await self.repo.update_with_optimistic_lock(
            tenant_id=tenant,
            run_id=run_id,
            expected_version=request.expected_version,
            status=new_status,
            payload_json=new_payload_json,
            audit_checksum=new_checksum,
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repo.otel_buffer.emit(
            "r41_f04.update_verification",
            {
                "tenant_id": tenant,
                "run_id": run_id,
                "version": updated.version,
                "status": updated.status,
            },
            duration_ms=latency_ms,
        )
        return self._build_response(
            updated,
            replayed=False,
            degraded=tenant in self.repo.degraded_tenants,
            latency_ms=latency_ms,
        )

    async def delete_extraction(self, tenant_id: str, run_id: str) -> dict[str, Any]:
        """Soft-delete citation extraction without refunding `prod_usage_ledger`."""
        tenant = _require_tenant_id(tenant_id)
        t0 = time.perf_counter()
        self.repo.rate_limiter.consume(tenant)

        await self.repo.soft_delete_cascade(tenant, run_id)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repo.otel_buffer.emit(
            "r41_f04.delete_extraction",
            {"tenant_id": tenant, "run_id": run_id},
            duration_ms=latency_ms,
        )
        return {
            "schema_version": SCHEMA_VERSION,
            "id": run_id,
            "tenant_id": tenant,
            "deleted": True,
            "usage_refunded": False,
            "deleted_at": utc_now_iso(),
        }

    async def stream_events(self, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        """Yield CloudEvents 1.0 SSE frames for a grounded PDF citation extraction."""
        extraction = await self.get_extraction(tenant_id, run_id)

        header_event = CloudEventEnvelope(
            source=CANONICAL_ROUTE,
            type=EVENT_TYPE,
            subject=extraction.id,
            data={
                "stage": "extraction_loaded",
                "tenant_id": extraction.tenant_id,
                "source_id": extraction.source_id,
                "document_sha256": extraction.document_sha256,
                "status": extraction.status,
                "version": extraction.version,
                "audit_checksum": extraction.audit_checksum,
                "citation_count": len(extraction.citations),
                "filtered_count": extraction.filtered_count,
            },
        )
        yield header_event.to_sse_frame()

        for citation in extraction.citations:
            span_event = CloudEventEnvelope(
                source=CANONICAL_ROUTE,
                type=EVENT_TYPE,
                subject=extraction.id,
                data={
                    "stage": "citation_span",
                    "tenant_id": extraction.tenant_id,
                    "span": citation.model_dump(),
                },
            )
            yield span_event.to_sse_frame()

        complete_event = CloudEventEnvelope(
            source=CANONICAL_ROUTE,
            type=EVENT_TYPE,
            subject=extraction.id,
            data={
                "stage": "stream_complete",
                "tenant_id": extraction.tenant_id,
                "run_id": extraction.id,
                "total_citations": len(extraction.citations),
            },
        )
        yield complete_event.to_sse_frame()

    def health_status(self, tenant_id: Optional[str] = None) -> dict[str, Any]:
        """Return per-tenant or aggregate circuit breaker and telemetry health."""
        if tenant_id is not None and tenant_id.strip():
            tenant = tenant_id.strip()
            breaker = self.repo.breaker_for(tenant)
            is_degraded = tenant in self.repo.degraded_tenants
            circuit_state = breaker.state.value
            failure_count = breaker.failure_count
            probe_allowed = breaker.allow_healthz_probe()
        else:
            is_degraded = bool(self.repo.degraded_tenants)
            circuit_state = "degraded" if is_degraded else "closed"
            failure_count = 0
            probe_allowed = True

        return {
            "feature_id": FEATURE_ID,
            "table_name": ENTITY_TABLE,
            "canonical_route": CANONICAL_ROUTE,
            "schema_version": SCHEMA_VERSION,
            "status": "degraded" if is_degraded else "ok",
            "circuit_state": circuit_state,
            "failure_count": failure_count,
            "probe_allowed": probe_allowed,
            "degraded_tenants": sorted(self.repo.degraded_tenants),
            "otel_span_count": self.repo.otel_buffer.count,
            "timestamp": utc_now_iso(),
        }


_PDF_CITATION_SERVICE: Optional[PdfCitationService] = None


def get_pdf_citation_service() -> PdfCitationService:
    """Return the process-wide singleton `PdfCitationService`."""
    global _PDF_CITATION_SERVICE
    if _PDF_CITATION_SERVICE is None:
        _PDF_CITATION_SERVICE = PdfCitationService()
    return _PDF_CITATION_SERVICE
