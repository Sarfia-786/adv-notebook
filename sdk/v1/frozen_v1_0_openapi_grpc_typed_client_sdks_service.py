"""Execution service for R41-F16 (Frozen v1.0 OpenAPI/gRPC & Typed Client SDKs)."""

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
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError
from sdk.v1.frozen_v1_0_openapi_grpc_typed_client_sdks_adapter import (
    SdkV1GrantRepository,
    compute_schema_freeze_digest,
    mint_sdk_api_key_bundle,
)
from sdk.v1.frozen_v1_0_openapi_grpc_typed_client_sdks_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    SdkV1GrantCreateRequest,
    SdkV1GrantListResponse,
    SdkV1GrantRunResponse,
    SdkV1GrantUpdateRequest,
    SdkV1GrantVerifyResponse,
)


class SdkV1GrantService:
    """Tenant-isolated frozen v1.0 OpenAPI/gRPC contract & API key grant service."""

    def __init__(self, repository: Optional[SdkV1GrantRepository] = None) -> None:
        self.repository = repository or SdkV1GrantRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        issued_token_once: Optional[str] = None,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> SdkV1GrantRunResponse:
        p = json.loads(record.payload_json)
        return SdkV1GrantRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            grant_name=str(p.get("grant_name", "")),
            contract_semver=str(p.get("contract_semver", "1.0.0")),
            sdk_targets=[str(t) for t in p.get("sdk_targets", [])],
            scopes=[str(s) for s in p.get("scopes", [])],
            key_prefix=str(p.get("key_prefix", "")),
            key_sha256=str(p.get("key_sha256", "")),
            schema_freeze_sha256=str(p.get("schema_freeze_sha256", "")),
            rotation_count=int(p.get("rotation_count", 0)),
            expires_in_days=int(p.get("expires_in_days", 90)),
            issued_token_once=issued_token_once,
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_grant(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: SdkV1GrantCreateRequest,
    ) -> tuple[SdkV1GrantRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier SDK grant."
                )
            return (
                self._to_response(
                    existing,
                    issued_token_once=None,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        targets: list[str] = sorted({str(t) for t in request.sdk_targets})
        raw_token, key_prefix, key_sha256, token_sha256 = mint_sdk_api_key_bundle(
            tenant_id=tenant_id,
            grant_name=request.grant_name,
            contract_semver=request.contract_semver,
        )
        freeze_digest = compute_schema_freeze_digest(
            contract_semver=request.contract_semver,
            sdk_targets=targets,
            openapi_spec_summary=request.openapi_spec_summary,
        )
        run_id = f"f16-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "grant_name": request.grant_name,
            "contract_semver": request.contract_semver,
            "sdk_targets": targets,
            "scopes": request.scopes,
            "key_prefix": key_prefix,
            "key_sha256": key_sha256,
            "token_sha256": token_sha256,
            "schema_freeze_sha256": freeze_digest,
            "rotation_count": 0,
            "expires_in_days": request.expires_in_days,
            "openapi_spec_summary": request.openapi_spec_summary,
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
            units=max(1, len(targets)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record,
                issued_token_once=raw_token,
                replayed=False,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            ),
            False,
        )

    async def verify_token(
        self,
        *,
        tenant_id: str,
        raw_token: str,
    ) -> SdkV1GrantVerifyResponse:
        clean_token = raw_token.strip()
        if not clean_token:
            return SdkV1GrantVerifyResponse(valid=False, grant_id=None, scopes=[])
        candidate_sha256 = sha256_hex(clean_token)
        records = await self.repository.list_by_tenant(tenant_id, limit=200, offset=0)
        for record in records:
            if record.status == "revoked":
                continue
            p: dict[str, Any] = json.loads(record.payload_json)
            stored_token_sha = str(p.get("token_sha256", ""))
            matched = False
            if stored_token_sha and hmac.compare_digest(
                stored_token_sha, candidate_sha256
            ):
                matched = True
            else:
                grant_name = str(p.get("grant_name", ""))
                semver = str(p.get("contract_semver", "1.0.0"))
                bound_candidate = sha256_hex(
                    f"{tenant_id}:{grant_name}:{semver}:{clean_token}"
                )
                stored_key_sha = str(p.get("key_sha256", ""))
                if stored_key_sha and hmac.compare_digest(
                    stored_key_sha, bound_candidate
                ):
                    matched = True
            if matched:
                return SdkV1GrantVerifyResponse(
                    valid=True,
                    grant_id=record.id,
                    scopes=[str(s) for s in p.get("scopes", [])],
                )
        return SdkV1GrantVerifyResponse(valid=False, grant_id=None, scopes=[])

    async def list_grants(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> SdkV1GrantListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return SdkV1GrantListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r, issued_token_once=None) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_grant(self, *, tenant_id: str, run_id: str) -> SdkV1GrantRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"SDK grant '{run_id}' not found.")
        return self._to_response(
            record,
            issued_token_once=None,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
        )

    async def update_grant(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: SdkV1GrantUpdateRequest,
    ) -> SdkV1GrantRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"SDK grant '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        scopes = [str(s) for s in payload.get("scopes", [])]
        for sc in request.add_scopes:
            clean = sc.strip().lower()
            if clean and clean not in scopes:
                scopes.append(clean)
        revoke_set = {sc.strip().lower() for sc in request.revoke_scopes}
        scopes = [sc for sc in scopes if sc not in revoke_set]
        if not scopes:
            raise InvalidInputError("An SDK grant must retain at least one scope.")
        payload["scopes"] = scopes

        next_status: str = existing.status
        issued_token_once: Optional[str] = None
        if request.rotate_key:
            raw_token, key_prefix, key_sha256, token_sha256 = mint_sdk_api_key_bundle(
                tenant_id=tenant_id,
                grant_name=str(payload.get("grant_name", "")),
                contract_semver=str(payload.get("contract_semver", "1.0.0")),
            )
            payload["key_prefix"] = key_prefix
            payload["key_sha256"] = key_sha256
            payload["token_sha256"] = token_sha256
            payload["rotation_count"] = int(payload.get("rotation_count", 0)) + 1
            next_status = "rotated"
            issued_token_once = raw_token

        if request.status_override is not None:
            next_status = request.status_override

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
            updated,
            issued_token_once=issued_token_once,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
        )

    async def delete_grant(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"SDK grant '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "contract.pinned",
                {
                    "run_id": record.id,
                    "contract_semver": payload.get("contract_semver"),
                    "schema_freeze_sha256": payload.get("schema_freeze_sha256"),
                },
            ),
            (
                "grant.verified",
                {
                    "run_id": record.id,
                    "status": record.status,
                    "version": record.version,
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


_SERVICE_INSTANCE: Optional[SdkV1GrantService] = None


def get_sdk_v1_service() -> SdkV1GrantService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = SdkV1GrantService()
    return _SERVICE_INSTANCE


def reset_sdk_v1_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
