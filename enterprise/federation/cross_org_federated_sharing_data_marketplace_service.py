"""Execution service for R41-F37 (Cross-Org Federated Sharing & Data Marketplace)."""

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
from enterprise.federation.cross_org_federated_sharing_data_marketplace_adapter import (
    FederationLinkRepository,
    negotiate_federation_capabilities,
    sign_federation_handshake,
    validate_partner_endpoint_url,
)
from enterprise.federation.cross_org_federated_sharing_data_marketplace_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    FederationCreateRequest,
    FederationListResponse,
    FederationRunResponse,
    FederationUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class FederationLinkService:
    """Tenant-isolated cross-org federated sharing & marketplace capability handshake service."""

    def __init__(self, repository: Optional[FederationLinkRepository] = None) -> None:
        self.repository = repository or FederationLinkRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> FederationRunResponse:
        p = json.loads(record.payload_json)
        neg_ms = float(p.get("negotiation_ms", 19.5))
        return FederationRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            partner_org_id=str(p.get("partner_org_id", "")),
            partner_endpoint_url=str(p.get("partner_endpoint_url", "")),
            negotiated_capabilities=[
                str(c) for c in p.get("negotiated_capabilities", [])
            ],
            negotiation_ms=neg_ms,
            negotiation_sla_met=neg_ms < 50.0,
            handshake_hmac_sha256=str(p.get("handshake_hmac_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_link(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: FederationCreateRequest,
    ) -> tuple[FederationRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        clean_url = validate_partner_endpoint_url(request.partner_endpoint_url)
        negotiated = negotiate_federation_capabilities(request.shared_capabilities)
        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier federation link."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        sig = sign_federation_handshake(
            tenant_id=tenant_id,
            partner_org_id=request.partner_org_id,
            partner_endpoint_url=clean_url,
            capabilities=negotiated,
        )
        run_id = f"f37-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "partner_org_id": request.partner_org_id,
            "partner_endpoint_url": clean_url,
            "negotiated_capabilities": negotiated,
            "negotiation_ms": request.negotiation_ms,
            "handshake_hmac_sha256": sig,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="active",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="active",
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
            units=1,
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_links(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> FederationListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return FederationListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_link(self, *, tenant_id: str, run_id: str) -> FederationRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Federation link '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_link(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: FederationUpdateRequest,
    ) -> FederationRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Federation link '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.shared_capabilities is not None:
            negotiated = negotiate_federation_capabilities(request.shared_capabilities)
            payload["negotiated_capabilities"] = negotiated
            payload["handshake_hmac_sha256"] = sign_federation_handshake(
                tenant_id=tenant_id,
                partner_org_id=str(payload.get("partner_org_id", "")),
                partner_endpoint_url=str(payload.get("partner_endpoint_url", "")),
                capabilities=negotiated,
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

    async def delete_link(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Federation link '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "handshake.verified",
                {
                    "run_id": record.id,
                    "partner_org_id": payload.get("partner_org_id"),
                    "negotiated_capabilities": payload.get("negotiated_capabilities"),
                },
            ),
            (
                "federation.active",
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


_SERVICE_INSTANCE: Optional[FederationLinkService] = None


def get_federation_link_service() -> FederationLinkService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = FederationLinkService()
    return _SERVICE_INSTANCE


def reset_federation_link_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
