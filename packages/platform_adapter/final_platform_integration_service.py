"""Execution service for R41-F40 (Final Platform Integration — P6: StrataIQ Intelligence Cloud)."""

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
from packages.platform_adapter.final_platform_integration_adapter import (
    PlatformP6BindingRepository,
    compute_binding_attestation_sha256,
    compute_platform_slas,
    compute_zed_token_sha256,
    validate_participating_repos,
)
from packages.platform_adapter.final_platform_integration_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    PlatformBindingCreateRequest,
    PlatformBindingListResponse,
    PlatformBindingRunResponse,
    PlatformBindingUpdateRequest,
)


class PlatformP6IntegrationService:
    """Tenant-isolated P6 StrataIQ Intelligence Cloud binding and attestation service."""

    def __init__(
        self, repository: Optional[PlatformP6BindingRepository] = None
    ) -> None:
        self.repository = repository or PlatformP6BindingRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> PlatformBindingRunResponse:
        p = json.loads(record.payload_json)
        raw_repos = p.get("participating_repos", [])
        repos = [str(r) for r in raw_repos] if isinstance(raw_repos, list) else []
        return PlatformBindingRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            platform_id=str(p.get("platform_id", "P6-StrataIQ")),
            participating_repos=repos,
            zed_token_sha256=str(p.get("zed_token_sha256", "")),
            standalone_fallback_enabled=bool(
                p.get("standalone_fallback_enabled", True)
            ),
            hop_overhead_ms=float(p.get("hop_overhead_ms", 0.0)),
            fallback_budget_ms=float(p.get("fallback_budget_ms", 0.0)),
            hop_sla_met=bool(p.get("hop_sla_met", False)),
            fallback_sla_met=bool(p.get("fallback_sla_met", False)),
            binding_attestation_sha256=str(p.get("binding_attestation_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_binding(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: PlatformBindingCreateRequest,
    ) -> tuple[PlatformBindingRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        validated_repos = validate_participating_repos(request.participating_repos)
        zed_token_sha256 = compute_zed_token_sha256(request.zed_token)

        fingerprint_payload = {
            "platform_id": request.platform_id,
            "participating_repos": validated_repos,
            "zed_token_sha256": zed_token_sha256,
            "standalone_fallback_enabled": request.standalone_fallback_enabled,
            "hop_overhead_ms": request.hop_overhead_ms,
            "fallback_budget_ms": request.fallback_budget_ms,
        }
        fingerprint = sha256_hex(canonical_json(fingerprint_payload))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier platform binding."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        hop_sla_met, fallback_sla_met = compute_platform_slas(
            hop_overhead_ms=request.hop_overhead_ms,
            fallback_budget_ms=request.fallback_budget_ms,
        )
        attestation = compute_binding_attestation_sha256(
            tenant_id=tenant_id,
            platform_id=request.platform_id,
            participating_repos=validated_repos,
            zed_token_sha256=zed_token_sha256,
            standalone_fallback_enabled=request.standalone_fallback_enabled,
            hop_overhead_ms=request.hop_overhead_ms,
            fallback_budget_ms=request.fallback_budget_ms,
        )
        status: str = (
            "bound"
            if (hop_sla_met and fallback_sla_met)
            else (
                "standalone_fallback"
                if request.standalone_fallback_enabled
                else "detached"
            )
        )
        run_id = f"f40-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "platform_id": request.platform_id,
            "participating_repos": validated_repos,
            "zed_token_sha256": zed_token_sha256,
            "standalone_fallback_enabled": request.standalone_fallback_enabled,
            "hop_overhead_ms": request.hop_overhead_ms,
            "fallback_budget_ms": request.fallback_budget_ms,
            "hop_sla_met": hop_sla_met,
            "fallback_sla_met": fallback_sla_met,
            "binding_attestation_sha256": attestation,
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
            units=max(1, len(validated_repos)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_bindings(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> PlatformBindingListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return PlatformBindingListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_binding(
        self, *, tenant_id: str, run_id: str
    ) -> PlatformBindingRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Platform binding '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_binding(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PlatformBindingUpdateRequest,
    ) -> PlatformBindingRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Platform binding '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.participating_repos is not None:
            payload["participating_repos"] = validate_participating_repos(
                request.participating_repos
            )
        if request.standalone_fallback_enabled is not None:
            payload["standalone_fallback_enabled"] = request.standalone_fallback_enabled

        hop_overhead_ms = float(payload.get("hop_overhead_ms", 0.0))
        fallback_budget_ms = float(payload.get("fallback_budget_ms", 0.0))
        hop_sla_met, fallback_sla_met = compute_platform_slas(
            hop_overhead_ms=hop_overhead_ms,
            fallback_budget_ms=fallback_budget_ms,
        )
        payload["hop_sla_met"] = hop_sla_met
        payload["fallback_sla_met"] = fallback_sla_met

        raw_repos = payload.get("participating_repos", [])
        repos = [str(r) for r in raw_repos] if isinstance(raw_repos, list) else []
        payload["binding_attestation_sha256"] = compute_binding_attestation_sha256(
            tenant_id=tenant_id,
            platform_id=str(payload.get("platform_id", "P6-StrataIQ")),
            participating_repos=repos,
            zed_token_sha256=str(payload.get("zed_token_sha256", "")),
            standalone_fallback_enabled=bool(
                payload.get("standalone_fallback_enabled", True)
            ),
            hop_overhead_ms=hop_overhead_ms,
            fallback_budget_ms=fallback_budget_ms,
        )

        next_status: str = (
            request.status_override
            if request.status_override is not None
            else (
                "bound"
                if (hop_sla_met and fallback_sla_met)
                else (
                    "standalone_fallback"
                    if bool(payload.get("standalone_fallback_enabled", True))
                    else "detached"
                )
            )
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

    async def delete_binding(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Platform binding '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "platform.bound",
                {
                    "run_id": record.id,
                    "platform_id": payload.get("platform_id"),
                    "participating_repos": payload.get("participating_repos"),
                    "standalone_fallback_enabled": payload.get(
                        "standalone_fallback_enabled"
                    ),
                },
            ),
            (
                "attestation.verified",
                {
                    "run_id": record.id,
                    "hop_sla_met": payload.get("hop_sla_met"),
                    "fallback_sla_met": payload.get("fallback_sla_met"),
                    "binding_attestation_sha256": payload.get(
                        "binding_attestation_sha256"
                    ),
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


_SERVICE_INSTANCE: Optional[PlatformP6IntegrationService] = None


def get_platform_p6_service() -> PlatformP6IntegrationService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = PlatformP6IntegrationService()
    return _SERVICE_INSTANCE


def reset_platform_p6_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
