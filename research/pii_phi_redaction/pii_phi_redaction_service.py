"""Service orchestration for R41-F70: Automated PII/PHI Redaction Before Cloud Synthesis."""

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
from research.pii_phi_redaction.pii_phi_redaction_adapter import (
    PiiPhiRedactionRepository,
    redact_pii_phi_text,
)
from research.pii_phi_redaction.pii_phi_redaction_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    PiiRedactionActionRequest,
    PiiRedactionActionResponse,
    PiiRedactionCreateRequest,
    PiiRedactionListResponse,
    PiiRedactionRunResponse,
    PiiRedactionUpdateRequest,
)


class PiiPhiRedactionService:
    """Orchestrates CRUD, HIPAA/GDPR redaction, SSE streaming, and health for R41-F70."""

    def __init__(self, repository: Optional[PiiPhiRedactionRepository] = None) -> None:
        self.repository = repository or PiiPhiRedactionRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> PiiRedactionRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return PiiRedactionRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            policy_name=str(data.get("policy_name", "")),
            compliance_standard=str(
                data.get("compliance_standard", "HIPAA_SAFE_HARBOR")
            ),
            total_redacted=int(data.get("total_redacted", 0)),
            safe_for_cloud=bool(data.get("safe_for_cloud", True)),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_redaction_policy(
        self,
        *,
        tenant_id: str,
        request: PiiRedactionCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> PiiRedactionRunResponse:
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

        run_id = f"pii-{uuid.uuid4().hex[:12]}"
        res = redact_pii_phi_text(
            run_id=run_id,
            tenant_id=tenant_id,
            raw_text=request.sample_text,
            compliance_standard=request.compliance_standard,
            reversible_token_map=request.reversible_token_map,
        )
        payload = {
            "policy_name": request.policy_name,
            "compliance_standard": request.compliance_standard,
            "total_redacted": res["total_redacted"],
            "safe_for_cloud": res["safe_for_cloud"],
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
            audit_checksum=res["redaction_sha256"],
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
        self.spans.emit("r41_f70.create_redaction_policy", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_redaction_policies(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> PiiRedactionListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return PiiRedactionListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_redaction_policy(
        self, *, tenant_id: str, run_id: str
    ) -> PiiRedactionRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"PII redaction policy '{run_id}' not found.")
        return self._to_response(rec)

    async def update_redaction_policy(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PiiRedactionUpdateRequest,
    ) -> PiiRedactionRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"PII redaction policy '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.policy_name is not None:
            payload["policy_name"] = request.policy_name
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

    async def delete_redaction_policy(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"PII redaction policy '{run_id}' not found.")
        return True

    async def redact_text(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: PiiRedactionActionRequest,
    ) -> PiiRedactionActionResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"PII redaction policy '{run_id}' not found.")
        result = redact_pii_phi_text(
            run_id=run_id,
            tenant_id=tenant_id,
            raw_text=request.raw_text,
            compliance_standard=request.compliance_standard,
            reversible_token_map=request.reversible_token_map,
        )
        return PiiRedactionActionResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"PII redaction policy '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.pii_redaction.completed",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[PiiPhiRedactionService] = None


def get_pii_phi_redaction_service() -> PiiPhiRedactionService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = PiiPhiRedactionService()
    return _service_singleton
