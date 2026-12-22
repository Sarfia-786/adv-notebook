"""Execution service for R41-F10 (R38 Unified AI Router & DLP Guardrails)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from ai.router.r38_unified_ai_router_dlp_guardrails_adapter import (
    AiRouterRepository,
    scan_and_apply_dlp,
    scan_dlp_and_select_model,
    select_pareto_model,
)
from ai.router.r38_unified_ai_router_dlp_guardrails_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    AiRouteEvaluateRequest,
    AiRouteEvaluateResponse,
    AiRouterCreateRequest,
    AiRouterListResponse,
    AiRouterRunResponse,
    AiRouterUpdateRequest,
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


class AiRouterService:
    """Tenant-isolated unified AI routing and DLP guardrail orchestration service."""

    def __init__(self, repository: Optional[AiRouterRepository] = None) -> None:
        self.repository = repository or AiRouterRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> AiRouterRunResponse:
        payload = json.loads(record.payload_json)
        return AiRouterRunResponse(
            schema_version=str(payload.get("schema_version", CONTRACT_VERSION)),
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            selected_provider=str(payload.get("selected_provider", "")),
            selected_model_id=str(payload.get("selected_model_id", "")),
            pareto_score=float(payload.get("pareto_score", 0.0)),
            dlp_findings_count=int(payload.get("dlp_findings_count", 0)),
            dlp_action_taken=str(payload.get("dlp_action_taken", "clean")),
            sanitized_prompt_sha256=str(payload.get("sanitized_prompt_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_route(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: AiRouterCreateRequest,
    ) -> tuple[AiRouterRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' was already used with a different payload."
                )
            elapsed = (time.perf_counter() - t0) * 1000.0
            return self._to_response(existing, replayed=True, latency_ms=elapsed), True

        sanitized_prompt, findings_count, dlp_action = scan_and_apply_dlp(
            request.prompt_text, request.dlp_mode
        )
        selected_model, pareto_score = select_pareto_model(
            request.candidates,
            request.max_cost_per_1k_usd,
            request.max_latency_ms,
        )
        sanitized_prompt_sha256 = sha256_hex(sanitized_prompt)

        run_id = f"r38-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "schema_version": request.schema_version,
            "selected_provider": selected_model.provider,
            "selected_model_id": selected_model.model_id,
            "pareto_score": pareto_score,
            "dlp_mode": request.dlp_mode,
            "dlp_findings_count": findings_count,
            "dlp_action_taken": dlp_action,
            "sanitized_prompt_sha256": sanitized_prompt_sha256,
            "max_cost_per_1k_usd": request.max_cost_per_1k_usd,
            "max_latency_ms": request.max_latency_ms,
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
        elapsed = (time.perf_counter() - t0) * 1000.0
        return self._to_response(saved, replayed=False, latency_ms=elapsed), False

    async def route_and_scan(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: AiRouteEvaluateRequest,
    ) -> AiRouteEvaluateResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"AI router trace '{run_id}' not found.")
        result = scan_dlp_and_select_model(
            request.prompt_text,
            request.candidates,
            redact_pii=request.redact_pii,
            block_on_secret=request.block_on_secret,
            max_latency_ms=request.max_latency_ms,
            max_cost_per_1k=request.max_cost_per_1k,
        )
        selected_raw = result["selected_model_id"]
        return AiRouteEvaluateResponse(
            schema_version=CONTRACT_VERSION,
            run_id=record.id,
            tenant_id=record.tenant_id,
            blocked=bool(result["blocked"]),
            dlp_findings=list(result["dlp_findings"]),
            sanitized_prompt=str(result["sanitized_prompt"]),
            selected_model_id=str(selected_raw) if selected_raw is not None else None,
            pareto_frontier=list(result["pareto_frontier"]),
            decision_sha256=str(result["decision_sha256"]),
        )

    async def get_route(self, *, tenant_id: str, run_id: str) -> AiRouterRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"AI router trace '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_routes(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> AiRouterListResponse:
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
        return AiRouterListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_route(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: AiRouterUpdateRequest,
    ) -> AiRouterRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"AI router trace '{run_id}' not found.")
        payload = json.loads(existing.payload_json)
        if request.dlp_mode is not None:
            payload["dlp_mode"] = request.dlp_mode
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

    async def delete_route(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        route = await self.get_route(tenant_id=tenant_id, run_id=run_id)
        stages = [
            (
                "dlp.scanned",
                {
                    "dlp_findings_count": route.dlp_findings_count,
                    "dlp_action_taken": route.dlp_action_taken,
                    "sanitized_prompt_sha256": route.sanitized_prompt_sha256,
                },
            ),
            (
                "model.selected",
                {
                    "selected_provider": route.selected_provider,
                    "selected_model_id": route.selected_model_id,
                    "pareto_score": route.pareto_score,
                },
            ),
            (
                "route.completed",
                {
                    "status": route.status,
                    "version": route.version,
                    "audit_checksum": route.audit_checksum,
                },
            ),
        ]
        for stage, details in stages:
            env = CloudEventEnvelope(
                source=CANONICAL_ROUTE,
                type=EVENT_TYPE,
                subject=route.id,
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


_DEFAULT_SERVICE: Optional[AiRouterService] = None


def get_ai_router_service() -> AiRouterService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = AiRouterService()
    return _DEFAULT_SERVICE
