"""Execution service for R41-F18 (R08 Zero-Knowledge E2EE Sensitive Vault Mode)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator, Sequence
from typing import Any, Optional

from api.auth_guard import ProdAuthError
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
from security.e2ee.r08_zero_knowledge_e2ee_sensitive_vault_mode_adapter import (
    AES_GCM_ALGORITHM,
    E2eeVaultRepository,
    rotate_vault_envelope,
    seal_vault_payload,
    unseal_vault_payload,
)
from security.e2ee.r08_zero_knowledge_e2ee_sensitive_vault_mode_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    E2eeVaultCheckAccessResponse,
    E2eeVaultCreateRequest,
    E2eeVaultDecryptResponse,
    E2eeVaultListResponse,
    E2eeVaultRunResponse,
    E2eeVaultUpdateRequest,
)


class ForbiddenError(ProdAuthError):
    """Raised when an authenticated principal is denied ReBAC access to an E2EE vault."""

    def __init__(self, detail: str) -> None:
        super().__init__(status_code=403, code="FORBIDDEN_PRINCIPAL", detail=detail)


def _normalize_principals(raw: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw:
        val = item.strip()
        if val and val not in seen:
            seen.add(val)
            cleaned.append(val)
    return cleaned


def _extract_principals(payload: dict[str, Any]) -> list[str]:
    raw_principals = payload.get("allowed_principals", [])
    if isinstance(raw_principals, list):
        return [str(item) for item in raw_principals]
    return []


def _is_principal_allowed(
    *,
    allowed_principals: list[str],
    actor_id: Optional[str],
    roles: Sequence[str],
) -> bool:
    if not allowed_principals:
        return True
    if any(r.lower() == "admin" for r in roles):
        return True
    if "*" in allowed_principals:
        return True
    if actor_id is not None and actor_id in allowed_principals:
        return True
    return False


def _enforce_rebac_access(
    *,
    run_id: str,
    allowed_principals: list[str],
    actor_id: Optional[str],
    roles: Sequence[str],
) -> None:
    if actor_id is None and not roles:
        return
    if not _is_principal_allowed(
        allowed_principals=allowed_principals,
        actor_id=actor_id,
        roles=roles,
    ):
        raise ForbiddenError(
            f"Principal '{actor_id or 'unknown'}' is not authorized to access E2EE vault '{run_id}'."
        )


class E2eeVaultService:
    """Tenant-isolated Zero-Knowledge E2EE Sensitive Vault service."""

    def __init__(self, repository: Optional[E2eeVaultRepository] = None) -> None:
        self.repository = repository or E2eeVaultRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> E2eeVaultRunResponse:
        p: dict[str, Any] = json.loads(record.payload_json)
        principals = _extract_principals(p)
        return E2eeVaultRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            vault_name=str(p.get("vault_name", "")),
            classification=str(p.get("classification", "restricted")),
            key_epoch=int(p.get("key_epoch", 1)),
            ciphertext_b64=str(p.get("ciphertext_b64", "")),
            nonce_b64=str(p.get("nonce_b64", "")),
            ciphertext_sha256=str(p.get("ciphertext_sha256", "")),
            encryption_algorithm=str(p.get("encryption_algorithm", AES_GCM_ALGORITHM)),
            allowed_principals=principals,
            rebac_decision=str(p.get("rebac_decision", "allow")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_vault(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: E2eeVaultCreateRequest,
    ) -> tuple[E2eeVaultRunResponse, bool]:
        t0 = time.perf_counter()
        if request.allow_plaintext_downgrade:
            raise InvalidInputError(
                "E2EE vault cannot silently downgrade to plaintext (SES-1)."
            )
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()

        principals = _normalize_principals(request.allowed_principals)
        if not principals:
            raise InvalidInputError(
                "E2EE vault requires at least one non-empty allowed principal."
            )

        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier E2EE vault."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        sealed = seal_vault_payload(
            tenant_id=tenant_id,
            vault_name=request.vault_name,
            key_epoch=request.key_epoch,
            plaintext_payload=request.plaintext_payload,
        )
        status = "sealed"
        run_id = f"r08-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "vault_name": request.vault_name,
            "classification": request.classification,
            "key_epoch": request.key_epoch,
            "ciphertext_b64": sealed["ciphertext_b64"],
            "nonce_b64": sealed["nonce_b64"],
            "ciphertext_sha256": sealed["ciphertext_sha256"],
            "encryption_algorithm": sealed["alg"],
            "allowed_principals": principals,
            "rebac_decision": "allow",
            "metadata": request.metadata,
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
        saved = await self.repository.create(
            PersistedFeatureRecord(
                id=run_id,
                tenant_id=tenant_id,
                idempotency_key=clean_key,
                request_fingerprint=fingerprint,
                status=status,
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
                saved,
                replayed=False,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            ),
            False,
        )

    async def get_vault(
        self,
        *,
        tenant_id: str,
        run_id: str,
        actor_id: Optional[str] = None,
        roles: Sequence[str] = (),
    ) -> E2eeVaultRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"E2EE vault '{run_id}' not found.")
        p: dict[str, Any] = json.loads(record.payload_json)
        _enforce_rebac_access(
            run_id=run_id,
            allowed_principals=_extract_principals(p),
            actor_id=actor_id,
            roles=roles,
        )
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def check_access(
        self,
        *,
        tenant_id: str,
        run_id: str,
        actor_id: str,
        roles: Sequence[str] = (),
    ) -> E2eeVaultCheckAccessResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"E2EE vault '{run_id}' not found.")
        p: dict[str, Any] = json.loads(record.payload_json)
        principals = _extract_principals(p)
        allowed = _is_principal_allowed(
            allowed_principals=principals,
            actor_id=actor_id,
            roles=roles,
        )
        if not allowed:
            raise ForbiddenError(
                f"Principal '{actor_id}' is not authorized to access E2EE vault '{run_id}'."
            )
        return E2eeVaultCheckAccessResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            actor_id=actor_id,
            allowed=True,
            rebac_decision="allow",
            allowed_principals=principals,
        )

    async def decrypt_vault(
        self,
        *,
        tenant_id: str,
        run_id: str,
        actor_id: str,
        roles: Sequence[str] = (),
    ) -> E2eeVaultDecryptResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"E2EE vault '{run_id}' not found.")
        p: dict[str, Any] = json.loads(record.payload_json)
        _enforce_rebac_access(
            run_id=run_id,
            allowed_principals=_extract_principals(p),
            actor_id=actor_id,
            roles=roles,
        )
        vault_name = str(p.get("vault_name", ""))
        key_epoch = int(p.get("key_epoch", 1))
        plaintext = unseal_vault_payload(
            tenant_id=tenant_id,
            vault_name=vault_name,
            key_epoch=key_epoch,
            ciphertext_b64=str(p.get("ciphertext_b64", "")),
            nonce_b64=str(p.get("nonce_b64", "")),
        )
        return E2eeVaultDecryptResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            vault_name=vault_name,
            key_epoch=key_epoch,
            encryption_algorithm=str(p.get("encryption_algorithm", AES_GCM_ALGORITHM)),
            plaintext_payload=plaintext,
            ciphertext_sha256=str(p.get("ciphertext_sha256", "")),
        )

    async def list_vaults(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> E2eeVaultListResponse:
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
        return E2eeVaultListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def update_vault(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: E2eeVaultUpdateRequest,
        actor_id: Optional[str] = None,
        roles: Sequence[str] = (),
    ) -> E2eeVaultRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"E2EE vault '{run_id}' not found.")

        p: dict[str, Any] = json.loads(existing.payload_json)
        current_principals = _extract_principals(p)
        _enforce_rebac_access(
            run_id=run_id,
            allowed_principals=current_principals,
            actor_id=actor_id,
            roles=roles,
        )

        if request.add_principals:
            current_principals = _normalize_principals(
                current_principals + request.add_principals
            )
        if request.revoke_principals:
            revoked_set = {
                item.strip() for item in request.revoke_principals if item.strip()
            }
            current_principals = [
                principal
                for principal in current_principals
                if principal not in revoked_set
            ]
        if not current_principals:
            raise InvalidInputError(
                "E2EE vault must retain at least one allowed principal."
            )
        p["allowed_principals"] = current_principals

        next_status: str = existing.status
        if request.rotate_key_epoch:
            old_epoch = int(p.get("key_epoch", 1))
            new_epoch = old_epoch + 1
            rotated = rotate_vault_envelope(
                tenant_id=tenant_id,
                vault_name=str(p.get("vault_name", "")),
                old_key_epoch=old_epoch,
                new_key_epoch=new_epoch,
                ciphertext_b64=str(p.get("ciphertext_b64", "")),
                nonce_b64=str(p.get("nonce_b64", "")),
            )
            p["key_epoch"] = new_epoch
            p["ciphertext_b64"] = rotated["ciphertext_b64"]
            p["nonce_b64"] = rotated["nonce_b64"]
            p["ciphertext_sha256"] = rotated["ciphertext_sha256"]
            p["encryption_algorithm"] = rotated["alg"]
            next_status = "rotated"

        if request.status_override is not None:
            next_status = request.status_override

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

    async def delete_vault(
        self,
        *,
        tenant_id: str,
        run_id: str,
        actor_id: Optional[str] = None,
        roles: Sequence[str] = (),
    ) -> dict[str, Any]:
        """Soft-delete vault record only; NEVER refunds immutable usage."""
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is not None:
            p: dict[str, Any] = json.loads(existing.payload_json)
            _enforce_rebac_access(
                run_id=run_id,
                allowed_principals=_extract_principals(p),
                actor_id=actor_id,
                roles=roles,
            )
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
            "usage_refunded": False,
        }

    async def stream_events(
        self,
        *,
        tenant_id: str,
        run_id: str,
        actor_id: Optional[str] = None,
        roles: Sequence[str] = (),
    ) -> AsyncIterator[str]:
        run = await self.get_vault(
            tenant_id=tenant_id, run_id=run_id, actor_id=actor_id, roles=roles
        )
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "rebac.evaluated",
                {
                    "vault_name": run.vault_name,
                    "classification": run.classification,
                    "rebac_decision": run.rebac_decision,
                    "principal_count": len(run.allowed_principals),
                },
            ),
            (
                "vault.encrypted",
                {
                    "encryption_algorithm": run.encryption_algorithm,
                    "key_epoch": run.key_epoch,
                    "ciphertext_sha256": run.ciphertext_sha256,
                },
            ),
            (
                "vault.sealed",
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


_DEFAULT_SERVICE: Optional[E2eeVaultService] = None


def get_e2ee_vault_service() -> E2eeVaultService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = E2eeVaultService()
    return _DEFAULT_SERVICE


def reset_e2ee_vault_service() -> None:
    global _DEFAULT_SERVICE
    _DEFAULT_SERVICE = None
