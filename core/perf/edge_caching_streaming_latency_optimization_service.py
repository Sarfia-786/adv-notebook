"""Execution service for R41-F21 (Edge Caching, Streaming & Latency Optimization)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from core.perf.edge_caching_streaming_latency_optimization_adapter import (
    PerfCacheRepository,
    compute_cache_key_digest,
    compute_perf_metrics,
    simulate_edge_lru_and_singleflight,
)
from core.perf.edge_caching_streaming_latency_optimization_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    EdgeCacheBenchmarkRequest,
    EdgeCacheBenchmarkResponse,
    PerfBenchmarkCreateRequest,
    PerfBenchmarkListResponse,
    PerfBenchmarkRunResponse,
    PerfBenchmarkUpdateRequest,
)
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


class PerfCacheService:
    """Tenant-isolated edge caching, singleflight coalescing & P95 latency service."""

    def __init__(self, repository: Optional[PerfCacheRepository] = None) -> None:
        self.repository = repository or PerfCacheRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> PerfBenchmarkRunResponse:
        p = json.loads(record.payload_json)
        return PerfBenchmarkRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            benchmark_name=str(p.get("benchmark_name", "")),
            cache_strategy=str(p.get("cache_strategy", "singleflight_lru")),
            ttl_seconds=int(p.get("ttl_seconds", 120)),
            baseline_p95_ms=float(p.get("baseline_p95_ms", 0.0)),
            observed_p95_ms=float(p.get("observed_p95_ms", 0.0)),
            p95_reduction_pct=float(p.get("p95_reduction_pct", 0.0)),
            sla_target_met=bool(p.get("sla_target_met", False)),
            coalescing_ratio=float(p.get("coalescing_ratio", 0.0)),
            cache_key_sha256=str(p.get("cache_key_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_benchmark(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: PerfBenchmarkCreateRequest,
    ) -> tuple[PerfBenchmarkRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier perf benchmark."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        reduction_pct, sla_met, coalescing_ratio = compute_perf_metrics(
            baseline_p95_ms=request.baseline_p95_ms,
            observed_p95_ms=request.observed_p95_ms,
            coalesced_requests=request.coalesced_requests,
            total_requests=request.total_requests,
        )
        cache_key_digest = compute_cache_key_digest(
            tenant_id=tenant_id,
            benchmark_name=request.benchmark_name,
            cache_strategy=request.cache_strategy,
            ttl_seconds=request.ttl_seconds,
        )
        status: str = "optimized" if sla_met else "below_target"
        run_id = f"f21-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "benchmark_name": request.benchmark_name,
            "cache_strategy": request.cache_strategy,
            "ttl_seconds": request.ttl_seconds,
            "baseline_p95_ms": request.baseline_p95_ms,
            "observed_p95_ms": request.observed_p95_ms,
            "coalesced_requests": request.coalesced_requests,
            "total_requests": request.total_requests,
            "p95_reduction_pct": reduction_pct,
            "sla_target_met": sla_met,
            "coalescing_ratio": coalescing_ratio,
            "cache_key_sha256": cache_key_digest,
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
            units=max(1, request.total_requests),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_benchmarks(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> PerfBenchmarkListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return PerfBenchmarkListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_benchmark(
        self, *, tenant_id: str, run_id: str
    ) -> PerfBenchmarkRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Perf benchmark '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_benchmark(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PerfBenchmarkUpdateRequest,
    ) -> PerfBenchmarkRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Perf benchmark '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.ttl_seconds is not None:
            payload["ttl_seconds"] = request.ttl_seconds
        if request.observed_p95_ms is not None:
            payload["observed_p95_ms"] = request.observed_p95_ms
        if request.coalesced_requests is not None:
            payload["coalesced_requests"] = request.coalesced_requests

        reduction_pct, sla_met, coalescing_ratio = compute_perf_metrics(
            baseline_p95_ms=float(payload.get("baseline_p95_ms", 1.0)),
            observed_p95_ms=float(payload.get("observed_p95_ms", 1.0)),
            coalesced_requests=int(payload.get("coalesced_requests", 0)),
            total_requests=int(payload.get("total_requests", 1)),
        )
        payload["p95_reduction_pct"] = reduction_pct
        payload["sla_target_met"] = sla_met
        payload["coalescing_ratio"] = coalescing_ratio

        next_status: str = (
            request.status_override
            if request.status_override is not None
            else ("optimized" if sla_met else "below_target")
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

    async def delete_benchmark(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "deleted": True,
            "id": run_id,
            "tenant_id": tenant_id,
            "usage_refunded": False,
        }

    async def run_cache_benchmark(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: EdgeCacheBenchmarkRequest,
    ) -> EdgeCacheBenchmarkResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Perf benchmark '{run_id}' not found.")
        result = simulate_edge_lru_and_singleflight(
            request_keys=request.request_keys,
            cache_capacity=request.cache_capacity,
            concurrent_burst_keys=request.concurrent_burst_keys,
            origin_latency_ms=request.origin_latency_ms,
            edge_latency_ms=request.edge_latency_ms,
        )
        return EdgeCacheBenchmarkResponse(
            run_id=run_id,
            tenant_id=tenant_id,
            total_requests=int(result["total_requests"]),
            cache_hits=int(result["cache_hits"]),
            cache_misses=int(result["cache_misses"]),
            evictions=int(result["evictions"]),
            hit_ratio=float(result["hit_ratio"]),
            singleflight_coalesced=int(result["singleflight_coalesced"]),
            estimated_p50_ms=float(result["estimated_p50_ms"]),
            estimated_p95_ms=float(result["estimated_p95_ms"]),
            benchmark_sha256=str(result["benchmark_sha256"]),
        )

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
            raise NotFoundError(f"Perf benchmark '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "singleflight.coalesced",
                {
                    "run_id": record.id,
                    "coalescing_ratio": payload.get("coalescing_ratio"),
                    "cache_strategy": payload.get("cache_strategy"),
                },
            ),
            (
                "latency.evaluated",
                {
                    "run_id": record.id,
                    "p95_reduction_pct": payload.get("p95_reduction_pct"),
                    "sla_target_met": payload.get("sla_target_met"),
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


_SERVICE_INSTANCE: Optional[PerfCacheService] = None


def get_perf_cache_service() -> PerfCacheService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = PerfCacheService()
    return _SERVICE_INSTANCE


def reset_perf_cache_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
