"""Execution service for R41-F35 (Self-Optimizing Autonomous Domain Agent v2)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from ai.autonomous_v2.self_optimizing_autonomous_domain_agent_v2_adapter import (
    AutonomousAgentV2Repository,
    compute_plan_digest,
    enforce_step_budget,
    is_spinup_sla_met,
    validate_and_order_plan_dag,
)
from ai.autonomous_v2.self_optimizing_autonomous_domain_agent_v2_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    AutonomousAgentCreateRequest,
    AutonomousAgentListResponse,
    AutonomousAgentRunResponse,
    AutonomousAgentUpdateRequest,
    PlanStepInput,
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


class AutonomousAgentV2Service:
    """Tenant-isolated self-optimizing autonomous domain agent v2 service."""

    def __init__(
        self, repository: Optional[AutonomousAgentV2Repository] = None
    ) -> None:
        self.repository = repository or AutonomousAgentV2Repository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> AutonomousAgentRunResponse:
        p: dict[str, Any] = json.loads(record.payload_json)
        raw_order = p.get("execution_order", [])
        execution_order = [str(item) for item in raw_order]
        return AutonomousAgentRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            agent_name=str(p.get("agent_name", "")),
            goal=str(p.get("goal", "")),
            max_steps=int(p.get("max_steps", 8)),
            sandbox_spinup_ms=float(p.get("sandbox_spinup_ms", 420.0)),
            spinup_sla_met=bool(p.get("spinup_sla_met", False)),
            execution_order=execution_order,
            step_count=int(p.get("step_count", len(execution_order))),
            plan_digest_sha256=str(p.get("plan_digest_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_run(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: AutonomousAgentCreateRequest,
    ) -> tuple[AutonomousAgentRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier agent run."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        enforce_step_budget(request.plan_steps, request.max_steps)
        execution_order = validate_and_order_plan_dag(request.plan_steps)
        spinup_sla_met = is_spinup_sla_met(request.sandbox_spinup_ms)
        plan_digest = compute_plan_digest(
            tenant_id=tenant_id,
            agent_name=request.agent_name,
            goal=request.goal,
            max_steps=request.max_steps,
            sandbox_spinup_ms=request.sandbox_spinup_ms,
            steps=request.plan_steps,
            execution_order=execution_order,
        )

        status = "planned"
        run_id = f"f35-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "agent_name": request.agent_name,
            "goal": request.goal,
            "max_steps": request.max_steps,
            "sandbox_spinup_ms": request.sandbox_spinup_ms,
            "spinup_sla_met": spinup_sla_met,
            "plan_steps": [step.model_dump() for step in request.plan_steps],
            "execution_order": execution_order,
            "step_count": len(request.plan_steps),
            "plan_digest_sha256": plan_digest,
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
            units=max(1, len(request.plan_steps)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_runs(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> AutonomousAgentListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return AutonomousAgentListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_run(
        self, *, tenant_id: str, run_id: str
    ) -> AutonomousAgentRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Autonomous agent run '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_run(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: AutonomousAgentUpdateRequest,
    ) -> AutonomousAgentRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Autonomous agent run '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        steps = [PlanStepInput.model_validate(s) for s in payload.get("plan_steps", [])]
        if request.add_steps:
            steps.extend(request.add_steps)

        max_steps = int(payload.get("max_steps", 8))
        enforce_step_budget(steps, max_steps)
        execution_order = validate_and_order_plan_dag(steps)

        agent_name = str(payload.get("agent_name", ""))
        goal = str(payload.get("goal", ""))
        sandbox_spinup_ms = float(payload.get("sandbox_spinup_ms", 420.0))
        spinup_sla_met = is_spinup_sla_met(sandbox_spinup_ms)
        plan_digest = compute_plan_digest(
            tenant_id=tenant_id,
            agent_name=agent_name,
            goal=goal,
            max_steps=max_steps,
            sandbox_spinup_ms=sandbox_spinup_ms,
            steps=steps,
            execution_order=execution_order,
        )

        payload["plan_steps"] = [step.model_dump() for step in steps]
        payload["execution_order"] = execution_order
        payload["step_count"] = len(steps)
        payload["spinup_sla_met"] = spinup_sla_met
        payload["plan_digest_sha256"] = plan_digest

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

    async def delete_run(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Autonomous agent run '{run_id}' not found.")
        payload: dict[str, Any] = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "agent.plan_validated",
                {
                    "run_id": record.id,
                    "step_count": payload.get("step_count"),
                    "max_steps": payload.get("max_steps"),
                    "execution_order": payload.get("execution_order"),
                },
            ),
            (
                "agent.run_ready",
                {
                    "run_id": record.id,
                    "status": record.status,
                    "sandbox_spinup_ms": payload.get("sandbox_spinup_ms"),
                    "spinup_sla_met": payload.get("spinup_sla_met"),
                    "plan_digest_sha256": payload.get("plan_digest_sha256"),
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


_SERVICE_INSTANCE: Optional[AutonomousAgentV2Service] = None


def get_autonomous_agent_v2_service() -> AutonomousAgentV2Service:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = AutonomousAgentV2Service()
    return _SERVICE_INSTANCE


def reset_autonomous_agent_v2_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
