"""Service orchestration for R41-F72: Immutable Research Provenance & Audit Ledger (R07)."""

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
from research.provenance_audit_ledger.provenance_audit_ledger_adapter import (
    ProvenanceAuditLedgerRepository,
    verify_provenance_hash_chain,
)
from research.provenance_audit_ledger.provenance_audit_ledger_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    ProvenanceLedgerCreateRequest,
    ProvenanceLedgerListResponse,
    ProvenanceLedgerRunResponse,
    ProvenanceLedgerUpdateRequest,
    ProvenanceVerifyRequest,
    ProvenanceVerifyResponse,
)


class ProvenanceAuditLedgerService:
    """Orchestrates CRUD, WORM hash-chain verification, SSE streaming, and health for R41-F72."""

    def __init__(
        self, repository: Optional[ProvenanceAuditLedgerRepository] = None
    ) -> None:
        self.repository = repository or ProvenanceAuditLedgerRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> ProvenanceLedgerRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return ProvenanceLedgerRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            brief_id=str(data.get("brief_id", "")),
            compliance_profile=str(data.get("compliance_profile", "SOC2_FDA_21CFR11")),
            entry_count=int(data.get("entry_count", 0)),
            chain_valid=bool(data.get("chain_valid", True)),
            head_hash=str(data.get("head_hash", "")),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_ledger(
        self,
        *,
        tenant_id: str,
        request: ProvenanceLedgerCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> ProvenanceLedgerRunResponse:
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

        run_id = f"prov-{uuid.uuid4().hex[:12]}"
        verified = verify_provenance_hash_chain(
            run_id=run_id, tenant_id=tenant_id, entries=request.entries
        )
        payload = {
            "brief_id": request.brief_id,
            "compliance_profile": request.compliance_profile,
            "entry_count": len(request.entries),
            "chain_valid": verified["chain_valid"],
            "head_hash": verified["head_hash"],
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
            audit_checksum=verified["receipt_sha256"],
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
        self.spans.emit("r41_f72.create_ledger", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_ledgers(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> ProvenanceLedgerListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return ProvenanceLedgerListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_ledger(
        self, *, tenant_id: str, run_id: str
    ) -> ProvenanceLedgerRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Provenance ledger '{run_id}' not found.")
        return self._to_response(rec)

    async def update_ledger(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: ProvenanceLedgerUpdateRequest,
    ) -> ProvenanceLedgerRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Provenance ledger '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        updated = await self.repository.update_with_optimistic_lock(
            tenant_id=tenant_id,
            run_id=run_id,
            expected_version=request.expected_version,
            status=next_status,
            payload_json=existing.payload_json,
            audit_checksum=existing.audit_checksum,
        )
        return self._to_response(updated)

    async def delete_ledger(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Provenance ledger '{run_id}' not found.")
        return True

    async def verify_chain(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: ProvenanceVerifyRequest,
    ) -> ProvenanceVerifyResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Provenance ledger '{run_id}' not found.")
        result = verify_provenance_hash_chain(
            run_id=run_id, tenant_id=tenant_id, entries=request.entries
        )
        return ProvenanceVerifyResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Provenance ledger '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.provenance_ledger.verified",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[ProvenanceAuditLedgerService] = None


def get_provenance_audit_ledger_service() -> ProvenanceAuditLedgerService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = ProvenanceAuditLedgerService()
    return _service_singleton
