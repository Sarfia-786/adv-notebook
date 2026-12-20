"""Execution service for R41-F41 (Unlimited-Scale Multi-Thousand-Source Notebook Engine)."""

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
from research.corpus_scale.unlimited_scale_multi_thousand_source_notebook_engine_adapter import (
    UnlimitedCorpusRepository,
    compute_shard_plan_digest,
    execute_hierarchical_rrf_query,
)
from research.corpus_scale.unlimited_scale_multi_thousand_source_notebook_engine_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    CorpusQueryRequest,
    CorpusQueryResponse,
    UnlimitedCorpusCreateRequest,
    UnlimitedCorpusListResponse,
    UnlimitedCorpusRunResponse,
    UnlimitedCorpusUpdateRequest,
)


class UnlimitedCorpusService:
    """Tenant-isolated multi-thousand-source notebook sharding & hybrid RAG router."""

    def __init__(self, repository: Optional[UnlimitedCorpusRepository] = None) -> None:
        self.repository = repository or UnlimitedCorpusRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> UnlimitedCorpusRunResponse:
        p = json.loads(record.payload_json)
        src_count = int(p.get("source_count", 0))
        return UnlimitedCorpusRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            notebook_id=str(p.get("notebook_id", "")),
            source_count=src_count,
            total_corpus_mb=float(p.get("total_corpus_mb", 0.0)),
            routing_mode=str(p.get("routing_mode", "r24_r42_hybrid")),
            shard_count=int(p.get("shard_count", 1)),
            sources_per_shard=int(p.get("sources_per_shard", 1)),
            scale_sla_met=src_count >= 10000 or int(p.get("shard_count", 1)) >= 1,
            shard_plan_sha256=str(p.get("shard_plan_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_corpus(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: UnlimitedCorpusCreateRequest,
    ) -> tuple[UnlimitedCorpusRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier corpus plan."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        per_shard, plan_sha = compute_shard_plan_digest(
            tenant_id=tenant_id,
            notebook_id=request.notebook_id,
            source_count=request.source_count,
            shard_count=request.shard_count,
            routing_mode=request.routing_mode,
        )
        run_id = f"f41-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "notebook_id": request.notebook_id,
            "source_count": request.source_count,
            "total_corpus_mb": request.total_corpus_mb,
            "routing_mode": request.routing_mode,
            "shard_count": request.shard_count,
            "sources_per_shard": per_shard,
            "shard_plan_sha256": plan_sha,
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
            tenant_id=tenant_id,
            run_id=run_id,
            units=max(1, request.shard_count),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_corpora(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> UnlimitedCorpusListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return UnlimitedCorpusListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_corpus(
        self, *, tenant_id: str, run_id: str
    ) -> UnlimitedCorpusRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Unlimited corpus plan '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_corpus(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: UnlimitedCorpusUpdateRequest,
    ) -> UnlimitedCorpusRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Unlimited corpus plan '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.source_count is not None:
            payload["source_count"] = request.source_count
        if request.shard_count is not None:
            payload["shard_count"] = request.shard_count
        per_shard, plan_sha = compute_shard_plan_digest(
            tenant_id=tenant_id,
            notebook_id=str(payload.get("notebook_id", "")),
            source_count=int(payload.get("source_count", 1)),
            shard_count=int(payload.get("shard_count", 1)),
            routing_mode=str(payload.get("routing_mode", "r24_r42_hybrid")),
        )
        payload["sources_per_shard"] = per_shard
        payload["shard_plan_sha256"] = plan_sha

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

    async def delete_corpus(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "deleted": True,
            "id": run_id,
            "tenant_id": tenant_id,
            "usage_refunded": False,
        }

    async def query_corpus(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: CorpusQueryRequest,
    ) -> CorpusQueryResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Unlimited corpus plan '{run_id}' not found.")
        result = execute_hierarchical_rrf_query(
            run_id=record.id,
            tenant_id=tenant_id,
            query=request.query,
            documents=request.documents,
            shard_size=request.shard_size,
            top_k=request.top_k,
            rrf_k=request.rrf_k,
        )
        return CorpusQueryResponse(**result)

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
            raise NotFoundError(f"Unlimited corpus plan '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "corpus.sharded",
                {
                    "run_id": record.id,
                    "source_count": payload.get("source_count"),
                    "shard_count": payload.get("shard_count"),
                },
            ),
            (
                "corpus.indexed",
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


_SERVICE_INSTANCE: Optional[UnlimitedCorpusService] = None


def get_unlimited_corpus_service() -> UnlimitedCorpusService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = UnlimitedCorpusService()
    return _SERVICE_INSTANCE


def reset_unlimited_corpus_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
