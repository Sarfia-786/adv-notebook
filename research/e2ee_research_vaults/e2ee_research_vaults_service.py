"""Service orchestration for R41-F69: R08 End-to-End Encrypted Private Research Vaults."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, AsyncIterator, Optional

from core.prod_kernel import (
    CloudEventEnvelope,
    OtelSpanRingBuffer,
    PersistedFeatureRecord,
    sha256_hex,
    utc_now_iso,
    validate_status_transition,
)
from open_notebook.exceptions import ConflictError, NotFoundError
from research.e2ee_research_vaults.e2ee_research_vaults_adapter import (
    E2eeResearchVaultRepository,
    seal_e2ee_vault_payload,
)
from research.e2ee_research_vaults.e2ee_research_vaults_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    E2eeSealRequest,
    E2eeSealResponse,
    E2eeVaultCreateRequest,
    E2eeVaultListResponse,
    E2eeVaultRunResponse,
    E2eeVaultUpdateRequest,
)


class E2eeResearchVaultService:
    """Orchestrates zero-knowledge E2EE vault CRUD, AES-256-GCM seal, SSE, and health."""

    def __init__(
        self, repository: Optional[E2eeResearchVaultRepository] = None
    ) -> None:
        self.repository = repository or E2eeResearchVaultRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> E2eeVaultRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return E2eeVaultRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            vault_name=str(data.get("vault_name", "")),
            key_id=str(data.get("key_id", "")),
            ciphertext_sha256=str(data.get("ciphertext_sha256", "")),
            blind_index_count=int(data.get("blind_index_count", 0)),
            server_rag_disabled=bool(data.get("server_rag_disabled", True)),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_vault(
        self,
        *,
        tenant_id: str,
        request: E2eeVaultCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> E2eeVaultRunResponse:
        t0 = time.perf_counter()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)
        idem = (idempotency_key or "").strip() or f"idem-{uuid.uuid4().hex}"
        fp = sha256_hex(json.dumps(request.model_dump(mode="json"), sort_keys=True))

        existing = await self.repository.get_by_idempotency_key(tenant_id, idem)
        if existing is not None:
            if existing.request_fingerprint != fp:
                raise ConflictError(
                    "Idempotency-Key already used with a different payload."
                )
            dt = (time.perf_counter() - t0) * 1000.0
            return self._to_response(
                existing,
                replayed=True,
                degraded=tenant_id in self.repository.degraded_tenants,
                latency_ms=dt,
            )

        run_id = f"vault-{uuid.uuid4().hex[:12]}"
        ct_hash = sha256_hex(f"{request.nonce_b64}:{request.ciphertext_b64}")
        payload = {
            "vault_name": request.vault_name,
            "key_id": request.key_id,
            "ciphertext_sha256": ct_hash,
            "blind_index_count": len(request.blind_index_terms),
            "server_rag_disabled": request.server_rag_disabled,
        }
        payload_json = json.dumps(payload, sort_keys=True)
        now = utc_now_iso()
        rec = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=idem,
            request_fingerprint=fp,
            status="active",
            version=1,
            payload_json=payload_json,
            audit_checksum=ct_hash,
            created_at=now,
            updated_at=now,
            deleted_at=None,
        )
        await self.repository.create(rec)
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=run_id,
            units=1,
            idempotency_key=idem,
        )
        dt = (time.perf_counter() - t0) * 1000.0
        self.spans.emit("r41_f69.create_vault", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_vaults(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> E2eeVaultListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return E2eeVaultListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_vault(self, *, tenant_id: str, run_id: str) -> E2eeVaultRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"E2EE vault '{run_id}' not found.")
        return self._to_response(rec)

    async def update_vault(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: E2eeVaultUpdateRequest,
    ) -> E2eeVaultRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"E2EE vault '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.key_id is not None:
            payload["key_id"] = request.key_id
        payload_json = json.dumps(payload, sort_keys=True)
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=next_status,
            payload_json=payload_json,
            audit_checksum=sha256_hex(payload_json),
        )
        return self._to_response(updated)

    async def delete_vault(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"E2EE vault '{run_id}' not found.")
        return True

    async def seal_payload(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: E2eeSealRequest,
    ) -> E2eeSealResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"E2EE vault '{run_id}' not found.")
        result = seal_e2ee_vault_payload(
            run_id=run_id,
            tenant_id=tenant_id,
            plaintext_utf8=request.plaintext_utf8,
            client_key_b64=request.client_key_b64,
            aad=request.aad,
            index_terms=request.index_terms,
        )
        return E2eeSealResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"E2EE vault '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.e2ee_vault.sealed",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[E2eeResearchVaultService] = None


def get_e2ee_research_vaults_service() -> E2eeResearchVaultService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = E2eeResearchVaultService()
    return _service_singleton
