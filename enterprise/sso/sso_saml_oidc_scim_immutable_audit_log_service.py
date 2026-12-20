"""Execution service for R41-F27 (SSO SAML/OIDC, SCIM & Immutable Audit Log)."""

from __future__ import annotations

import hmac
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
from enterprise.sso.sso_saml_oidc_scim_immutable_audit_log_adapter import (
    EnterpriseSsoRepository,
    compute_audit_chain_digest,
    map_scim_group_to_rebac_tuples,
    validate_idp_issuer_url,
)
from enterprise.sso.sso_saml_oidc_scim_immutable_audit_log_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    EnterpriseSsoAuditVerifyResponse,
    EnterpriseSsoCreateRequest,
    EnterpriseSsoListResponse,
    EnterpriseSsoRunResponse,
    EnterpriseSsoUpdateRequest,
)
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError


class EnterpriseSsoScimService:
    """Tenant-isolated SSO (SAML/OIDC), SCIM-to-ReBAC mapper & immutable audit log service."""

    def __init__(self, repository: Optional[EnterpriseSsoRepository] = None) -> None:
        self.repository = repository or EnterpriseSsoRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> EnterpriseSsoRunResponse:
        p = json.loads(record.payload_json)
        tuples = [str(t) for t in p.get("rebac_tuples", [])]
        return EnterpriseSsoRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            idp_protocol=str(p.get("idp_protocol", "oidc")),
            issuer_url=str(p.get("issuer_url", "")),
            scim_group_id=str(p.get("scim_group_id", "")),
            target_resource=str(p.get("target_resource", "")),
            rebac_relation=str(p.get("rebac_relation", "editor")),
            member_count=len(tuples),
            rebac_tuples=tuples,
            audit_chain_sha256=str(p.get("audit_chain_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_scim_sync(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: EnterpriseSsoCreateRequest,
    ) -> tuple[EnterpriseSsoRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        clean_issuer = validate_idp_issuer_url(request.issuer_url)
        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier SCIM sync."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        members = sorted({m.strip() for m in request.member_ids if m.strip()})
        tuples = map_scim_group_to_rebac_tuples(
            tenant_id=tenant_id,
            target_resource=request.target_resource,
            rebac_relation=request.rebac_relation,
            member_ids=members,
        )
        chain_digest = compute_audit_chain_digest(
            previous_digest=GENESIS_CHECKSUM,
            scim_group_id=request.scim_group_id,
            tuples=tuples,
        )
        run_id = f"f27-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "idp_protocol": request.idp_protocol,
            "issuer_url": clean_issuer,
            "scim_group_id": request.scim_group_id,
            "target_resource": request.target_resource,
            "rebac_relation": request.rebac_relation,
            "member_ids": members,
            "rebac_tuples": tuples,
            "previous_audit_chain_sha256": GENESIS_CHECKSUM,
            "audit_chain_sha256": chain_digest,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="synced",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="synced",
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
            units=max(1, len(tuples)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_scim_syncs(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> EnterpriseSsoListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return EnterpriseSsoListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_scim_sync(
        self, *, tenant_id: str, run_id: str
    ) -> EnterpriseSsoRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"SCIM sync '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def verify_audit_chain(
        self, *, tenant_id: str, run_id: str
    ) -> EnterpriseSsoAuditVerifyResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"SCIM sync '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stored_digest = str(payload.get("audit_chain_sha256", ""))
        prev_digest = str(payload.get("previous_audit_chain_sha256", GENESIS_CHECKSUM))
        tuples = [str(t) for t in payload.get("rebac_tuples", [])]
        recomputed = compute_audit_chain_digest(
            previous_digest=prev_digest,
            scim_group_id=str(payload.get("scim_group_id", "")),
            tuples=tuples,
        )
        valid = bool(stored_digest) and hmac.compare_digest(recomputed, stored_digest)
        return EnterpriseSsoAuditVerifyResponse(
            valid=valid,
            audit_chain_sha256=stored_digest,
            version=record.version,
        )

    async def update_scim_sync(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: EnterpriseSsoUpdateRequest,
    ) -> EnterpriseSsoRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"SCIM sync '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        members_set = {str(m) for m in payload.get("member_ids", [])}
        for m in request.add_members:
            if m.strip():
                members_set.add(m.strip())
        for m in request.remove_members:
            members_set.discard(m.strip())
        members = sorted(members_set)

        relation = (
            request.rebac_relation
            if request.rebac_relation is not None
            else str(payload.get("rebac_relation", "editor"))
        )
        tuples = map_scim_group_to_rebac_tuples(
            tenant_id=tenant_id,
            target_resource=str(payload.get("target_resource", "")),
            rebac_relation=relation,
            member_ids=members,
        )
        prev_chain = str(payload.get("audit_chain_sha256", GENESIS_CHECKSUM))
        payload["member_ids"] = members
        payload["rebac_relation"] = relation
        payload["rebac_tuples"] = tuples
        payload["previous_audit_chain_sha256"] = prev_chain
        payload["audit_chain_sha256"] = compute_audit_chain_digest(
            previous_digest=prev_chain,
            scim_group_id=str(payload.get("scim_group_id", "")),
            tuples=tuples,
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

    async def delete_scim_sync(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"SCIM sync '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "scim.mapped",
                {
                    "run_id": record.id,
                    "scim_group_id": payload.get("scim_group_id"),
                    "tuple_count": len(payload.get("rebac_tuples", [])),
                },
            ),
            (
                "audit.sealed",
                {
                    "run_id": record.id,
                    "audit_chain_sha256": payload.get("audit_chain_sha256"),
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


_SERVICE_INSTANCE: Optional[EnterpriseSsoScimService] = None


def get_enterprise_sso_service() -> EnterpriseSsoScimService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = EnterpriseSsoScimService()
    return _SERVICE_INSTANCE


def reset_enterprise_sso_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
