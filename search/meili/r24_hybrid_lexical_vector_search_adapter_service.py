"""Execution service for R41-F14 (R24 Hybrid Lexical-Vector Search Adapter)."""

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
from search.meili.r24_hybrid_lexical_vector_search_adapter_adapter import (
    HybridSearchRepository,
    fuse_bm25_and_vector_rrf,
)
from search.meili.r24_hybrid_lexical_vector_search_adapter_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    HybridSearchCreateRequest,
    HybridSearchListResponse,
    HybridSearchQueryRequest,
    HybridSearchQueryResponse,
    HybridSearchRunResponse,
    HybridSearchUpdateRequest,
)


class HybridSearchService:
    """Tenant-isolated hybrid BM25 + vector RRF search and checkpoint sync service."""

    def __init__(self, repository: Optional[HybridSearchRepository] = None) -> None:
        self.repository = repository or HybridSearchRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> HybridSearchRunResponse:
        payload = json.loads(record.payload_json)
        ranked_results = list(payload.get("ranked_results", []))
        return HybridSearchRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            query=str(payload.get("query", "")),
            rrf_k=int(payload.get("rrf_k", 60)),
            result_count=int(payload.get("result_count", len(ranked_results))),
            ranked_results=ranked_results,
            checkpoint_cursor=str(payload.get("checkpoint_cursor", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    def run_ephemeral_query(
        self,
        *,
        tenant_id: str,
        request: HybridSearchQueryRequest,
    ) -> HybridSearchQueryResponse:
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)
        ranked_results, checkpoint_cursor = fuse_bm25_and_vector_rrf(
            candidates=request.candidates,
            rrf_k=request.rrf_k,
            top_k=request.top_k,
            query_text=request.query,
        )
        elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
        return HybridSearchQueryResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            query=request.query,
            rrf_k=request.rrf_k,
            result_count=len(ranked_results),
            ranked_results=ranked_results,
            checkpoint_cursor=checkpoint_cursor,
            latency_ms=elapsed,
        )

    async def create_search(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: HybridSearchCreateRequest,
    ) -> tuple[HybridSearchRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier hybrid search payload."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        ranked_results, checkpoint_cursor = fuse_bm25_and_vector_rrf(
            candidates=request.candidates,
            rrf_k=request.rrf_k,
            top_k=request.top_k,
            query_text=request.query,
        )
        run_id = f"r24-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "query": request.query,
            "rrf_k": request.rrf_k,
            "top_k": request.top_k,
            "result_count": len(ranked_results),
            "ranked_results": ranked_results,
            "checkpoint_cursor": checkpoint_cursor,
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
            units=max(1, len(request.candidates)),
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

    async def get_search(
        self, *, tenant_id: str, run_id: str
    ) -> HybridSearchRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Hybrid search run '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_searches(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> HybridSearchListResponse:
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
        return HybridSearchListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_checkpoint(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: HybridSearchUpdateRequest,
    ) -> HybridSearchRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Hybrid search run '{run_id}' not found.")
        payload = json.loads(existing.payload_json)
        payload["checkpoint_cursor"] = request.checkpoint_cursor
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

    async def delete_search(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_search(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "rrf.fused",
                {
                    "rrf_k": run.rrf_k,
                    "result_count": run.result_count,
                },
            ),
            (
                "checkpoint.synced",
                {
                    "checkpoint_cursor": run.checkpoint_cursor,
                    "query": run.query,
                },
            ),
            (
                "search.completed",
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


_DEFAULT_SERVICE: Optional[HybridSearchService] = None


def get_hybrid_search_service() -> HybridSearchService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = HybridSearchService()
    return _DEFAULT_SERVICE
