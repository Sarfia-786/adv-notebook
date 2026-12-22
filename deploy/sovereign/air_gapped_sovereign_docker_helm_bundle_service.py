"""Execution service for R41-F31 (Air-Gapped Sovereign Docker/Helm Bundle)."""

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
from deploy.sovereign.air_gapped_sovereign_docker_helm_bundle_adapter import (
    SovereignDeployRepository,
    compute_gitops_manifest_digest,
    render_sovereign_manifests,
    validate_mirror_registry_url,
    validate_pinned_image_digests,
)
from deploy.sovereign.air_gapped_sovereign_docker_helm_bundle_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    SovereignDeployCreateRequest,
    SovereignDeployListResponse,
    SovereignDeployRunResponse,
    SovereignDeployUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class SovereignDeployService:
    """Tenant-isolated air-gapped sovereign Docker/Helm GitOps reconciliation service."""

    def __init__(self, repository: Optional[SovereignDeployRepository] = None) -> None:
        self.repository = repository or SovereignDeployRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> SovereignDeployRunResponse:
        p = json.loads(record.payload_json)
        boot_s = float(p.get("boot_time_seconds", 54.0))
        raw_manifests = p.get("rendered_manifests", {})
        rendered_manifests: dict[str, str] = (
            {str(k): str(v) for k, v in raw_manifests.items()}
            if isinstance(raw_manifests, dict)
            else {}
        )
        return SovereignDeployRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            release_version=str(p.get("release_version", "")),
            target_cluster=str(p.get("target_cluster", "")),
            air_gapped=bool(p.get("air_gapped", True)),
            boot_time_seconds=boot_s,
            boot_sla_met=boot_s < 90.0,
            pinned_image_count=len(p.get("pinned_digests", [])),
            gitops_manifest_sha256=str(p.get("gitops_manifest_sha256", "")),
            rendered_manifests=rendered_manifests,
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_release(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: SovereignDeployCreateRequest,
    ) -> tuple[SovereignDeployRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        pinned_digests = validate_pinned_image_digests(request.image_digests)
        clean_mirror: Optional[str] = None
        if request.mirror_registry_url:
            clean_mirror = validate_mirror_registry_url(request.mirror_registry_url)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier release."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        rendered_manifests = render_sovereign_manifests(
            release_version=request.release_version,
            target_cluster=request.target_cluster,
            air_gapped=request.air_gapped,
            pinned_digests=pinned_digests,
            mirror_registry_url=clean_mirror,
        )
        manifest_sha = compute_gitops_manifest_digest(
            release_version=request.release_version,
            target_cluster=request.target_cluster,
            air_gapped=request.air_gapped,
            pinned_digests=pinned_digests,
            rendered_manifests=rendered_manifests,
        )
        run_id = f"f31-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "release_version": request.release_version,
            "target_cluster": request.target_cluster,
            "air_gapped": request.air_gapped,
            "boot_time_seconds": request.boot_time_seconds,
            "pinned_digests": pinned_digests,
            "mirror_registry_url": clean_mirror,
            "rendered_manifests": rendered_manifests,
            "gitops_manifest_sha256": manifest_sha,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="staged",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="staged",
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
            units=max(1, len(pinned_digests)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_releases(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> SovereignDeployListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return SovereignDeployListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_release(
        self, *, tenant_id: str, run_id: str
    ) -> SovereignDeployRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Sovereign release '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_release(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: SovereignDeployUpdateRequest,
    ) -> SovereignDeployRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Sovereign release '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.boot_time_seconds is not None:
            payload["boot_time_seconds"] = request.boot_time_seconds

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

    async def delete_release(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Sovereign release '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "gitops.pinned",
                {
                    "run_id": record.id,
                    "release_version": payload.get("release_version"),
                    "gitops_manifest_sha256": payload.get("gitops_manifest_sha256"),
                },
            ),
            (
                "cluster.reconciled",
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


_SERVICE_INSTANCE: Optional[SovereignDeployService] = None


def get_sovereign_deploy_service() -> SovereignDeployService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = SovereignDeployService()
    return _SERVICE_INSTANCE


def reset_sovereign_deploy_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
