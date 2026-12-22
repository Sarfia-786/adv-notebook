"""Execution service for R41-F25 (R16 Feature Flags & Controlled Rollout SDK)."""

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
from flags.growthbook.r16_feature_flags_controlled_rollout_sdk_adapter import (
    FeatureFlagsRepository,
    evaluate_sticky_bucket,
)
from flags.growthbook.r16_feature_flags_controlled_rollout_sdk_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    FeatureFlagCreateRequest,
    FeatureFlagEvaluateRequest,
    FeatureFlagEvaluateResponse,
    FeatureFlagListResponse,
    FeatureFlagRunResponse,
    FeatureFlagUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class FeatureFlagsService:
    """Tenant-isolated deterministic feature flags & controlled rollout service."""

    def __init__(self, repository: Optional[FeatureFlagsRepository] = None) -> None:
        self.repository = repository or FeatureFlagsRepository()

    def evaluate_stateless(
        self,
        *,
        tenant_id: str,
        request: FeatureFlagEvaluateRequest,
    ) -> FeatureFlagEvaluateResponse:
        """Evaluate a flag in-memory with zero SurrealDB writes and perf_counter latency."""
        t0 = time.perf_counter()
        decision = evaluate_sticky_bucket(
            tenant_id=tenant_id,
            flag_key=request.flag_key,
            subject_key=request.subject_key,
            rollout_pct=request.rollout_pct,
            variants=request.variants,
            kill_switch=request.kill_switch,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 4)
        return FeatureFlagEvaluateResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            flag_key=request.flag_key,
            subject_key=request.subject_key,
            environment=request.environment,
            rollout_pct=request.rollout_pct,
            kill_switch=request.kill_switch,
            enabled=decision.enabled,
            assigned_variant=decision.assigned_variant,
            bucket_bps=decision.bucket_bps,
            threshold_bps=decision.threshold_bps,
            decision_reason=decision.reason,
            attributes_echo=dict(request.attributes),
            stateless=True,
            evaluation_latency_ms=elapsed_ms,
        )

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> FeatureFlagRunResponse:
        p: dict[str, Any] = json.loads(record.payload_json)
        raw_variants = p.get("variants", ["control", "treatment"])
        variants = (
            [str(v) for v in raw_variants]
            if isinstance(raw_variants, list)
            else ["control", "treatment"]
        )
        return FeatureFlagRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            flag_key=str(p.get("flag_key", "")),
            subject_key=str(p.get("subject_key", "")),
            environment=str(p.get("environment", "prod")),
            rollout_pct=float(p.get("rollout_pct", 0.0)),
            variants=variants,
            kill_switch=bool(p.get("kill_switch", False)),
            enabled=bool(p.get("enabled", False)),
            assigned_variant=str(p.get("assigned_variant", "control")),
            bucket_bps=int(p.get("bucket_bps", 0)),
            threshold_bps=int(p.get("threshold_bps", 0)),
            decision_reason=str(p.get("decision_reason", "outside_rollout")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def evaluate_flag(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: FeatureFlagCreateRequest,
    ) -> tuple[FeatureFlagRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier flag assignment."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        decision = evaluate_sticky_bucket(
            tenant_id=tenant_id,
            flag_key=request.flag_key,
            subject_key=request.subject_key,
            rollout_pct=request.rollout_pct,
            variants=request.variants,
            kill_switch=request.kill_switch,
        )
        next_status: str = "killed" if request.kill_switch else "active"
        run_id = f"r16-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "flag_key": request.flag_key,
            "subject_key": request.subject_key,
            "environment": request.environment,
            "rollout_pct": request.rollout_pct,
            "variants": list(request.variants),
            "kill_switch": request.kill_switch,
            "enabled": decision.enabled,
            "assigned_variant": decision.assigned_variant,
            "bucket_bps": decision.bucket_bps,
            "threshold_bps": decision.threshold_bps,
            "decision_reason": decision.reason,
            "bucket_hash": decision.bucket_hash,
            "metadata": request.metadata,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=next_status,
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        saved = await self.repository.create(
            PersistedFeatureRecord(
                id=run_id,
                tenant_id=tenant_id,
                idempotency_key=clean_key,
                request_fingerprint=fingerprint,
                status=next_status,
                payload_json=payload_json,
                audit_checksum=checksum,
                version=1,
                created_at=now,
                updated_at=now,
            )
        )
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=saved.id,
            units=1,
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                saved, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def get_assignment(
        self, *, tenant_id: str, run_id: str
    ) -> FeatureFlagRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Feature flag assignment '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def list_assignments(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> FeatureFlagListResponse:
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
        return FeatureFlagListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_assignment(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: FeatureFlagUpdateRequest,
    ) -> FeatureFlagRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Feature flag assignment '{run_id}' not found.")
        p: dict[str, Any] = json.loads(existing.payload_json)
        rollout_pct = (
            request.rollout_pct
            if request.rollout_pct is not None
            else float(p.get("rollout_pct", 0.0))
        )
        kill_switch = (
            request.kill_switch
            if request.kill_switch is not None
            else bool(p.get("kill_switch", False))
        )
        raw_variants = p.get("variants", ["control", "treatment"])
        variants = (
            [str(v) for v in raw_variants]
            if isinstance(raw_variants, list)
            else ["control", "treatment"]
        )
        decision = evaluate_sticky_bucket(
            tenant_id=tenant_id,
            flag_key=str(p.get("flag_key", "")),
            subject_key=str(p.get("subject_key", "")),
            rollout_pct=rollout_pct,
            variants=variants,
            kill_switch=kill_switch,
        )
        p["rollout_pct"] = rollout_pct
        p["kill_switch"] = kill_switch
        p["enabled"] = decision.enabled
        p["assigned_variant"] = decision.assigned_variant
        p["bucket_bps"] = decision.bucket_bps
        p["threshold_bps"] = decision.threshold_bps
        p["decision_reason"] = decision.reason
        p["bucket_hash"] = decision.bucket_hash

        next_status: str = (
            request.status_override
            if request.status_override is not None
            else ("killed" if kill_switch else existing.status)
        )
        payload_json = canonical_json(p)
        checksum = compute_audit_checksum(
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
            audit_checksum=checksum,
        )
        return self._to_response(
            updated, latency_ms=(time.perf_counter() - t0) * 1000.0
        )

    async def delete_assignment(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        run = await self.get_assignment(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "flag.bucketed",
                {
                    "flag_key": run.flag_key,
                    "subject_key": run.subject_key,
                    "bucket_bps": run.bucket_bps,
                    "threshold_bps": run.threshold_bps,
                },
            ),
            (
                "flag.decided",
                {
                    "enabled": run.enabled,
                    "assigned_variant": run.assigned_variant,
                    "kill_switch": run.kill_switch,
                    "decision_reason": run.decision_reason,
                },
            ),
            (
                "assignment.sealed",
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


_DEFAULT_SERVICE: Optional[FeatureFlagsService] = None


def get_feature_flags_service() -> FeatureFlagsService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = FeatureFlagsService()
    return _DEFAULT_SERVICE


def reset_feature_flags_service() -> None:
    global _DEFAULT_SERVICE
    _DEFAULT_SERVICE = None
