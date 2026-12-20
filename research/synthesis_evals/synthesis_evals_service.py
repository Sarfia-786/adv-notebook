"""Service orchestration for R41-F75: R16 Synthesis Prompt, Chunking & Citation-Mode Evals."""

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
from research.synthesis_evals.synthesis_evals_adapter import (
    SynthesisEvalsRepository,
    evaluate_synthesis_ab_gate,
)
from research.synthesis_evals.synthesis_evals_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    SynthesisEvalCreateRequest,
    SynthesisEvalListResponse,
    SynthesisEvalRunRequest,
    SynthesisEvalRunResponse,
    SynthesisEvalRunResponseAction,
    SynthesisEvalUpdateRequest,
)


class SynthesisEvalsService:
    """Orchestrates CRUD, A/B eval gating, SSE streaming, and health for R41-F75."""

    def __init__(self, repository: Optional[SynthesisEvalsRepository] = None) -> None:
        self.repository = repository or SynthesisEvalsRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> SynthesisEvalRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return SynthesisEvalRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            title=str(data.get("title", "")),
            citation_mode=str(data.get("citation_mode", "inline")),
            chunk_strategy=str(data.get("chunk_strategy", "semantic")),
            baseline_variant_id=str(data.get("baseline_variant_id", "")),
            candidate_variant_id=str(data.get("candidate_variant_id", "")),
            precision_delta=float(data.get("precision_delta", 0.0)),
            hallucination_delta=float(data.get("hallucination_delta", 0.0)),
            latency_delta_ms=float(data.get("latency_delta_ms", 0.0)),
            promote_candidate=bool(data.get("promote_candidate", False)),
            blocking_reasons=list(data.get("blocking_reasons", [])),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_eval(
        self,
        *,
        tenant_id: str,
        request: SynthesisEvalCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> SynthesisEvalRunResponse:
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

        run_id = f"seval-{uuid.uuid4().hex[:12]}"
        evaluated = evaluate_synthesis_ab_gate(
            run_id=run_id,
            tenant_id=tenant_id,
            baseline=request.baseline,
            candidate=request.candidate,
            max_hallucination_regression=request.max_hallucination_regression,
        )
        payload = {
            "title": request.title,
            "citation_mode": request.citation_mode,
            "chunk_strategy": request.chunk_strategy,
            "baseline_variant_id": evaluated["baseline_variant_id"],
            "candidate_variant_id": evaluated["candidate_variant_id"],
            "precision_delta": evaluated["precision_delta"],
            "hallucination_delta": evaluated["hallucination_delta"],
            "latency_delta_ms": evaluated["latency_delta_ms"],
            "promote_candidate": evaluated["promote_candidate"],
            "blocking_reasons": evaluated["blocking_reasons"],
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
            audit_checksum=evaluated["eval_sha256"],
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
        self.spans.emit("r41_f75.create_eval", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_evals(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> SynthesisEvalListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return SynthesisEvalListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_eval(
        self, *, tenant_id: str, run_id: str
    ) -> SynthesisEvalRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Synthesis eval '{run_id}' not found.")
        return self._to_response(rec)

    async def update_eval(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: SynthesisEvalUpdateRequest,
    ) -> SynthesisEvalRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Synthesis eval '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if request.title is not None:
            payload["title"] = request.title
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

    async def delete_eval(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Synthesis eval '{run_id}' not found.")
        return True

    async def run_eval(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: SynthesisEvalRunRequest,
    ) -> SynthesisEvalRunResponseAction:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Synthesis eval '{run_id}' not found.")
        result = evaluate_synthesis_ab_gate(
            run_id=run_id,
            tenant_id=tenant_id,
            baseline=request.baseline,
            candidate=request.candidate,
            max_hallucination_regression=request.max_hallucination_regression,
        )
        return SynthesisEvalRunResponseAction.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Synthesis eval '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.synthesis_evals.evaluated",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[SynthesisEvalsService] = None


def get_synthesis_evals_service() -> SynthesisEvalsService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = SynthesisEvalsService()
    return _service_singleton
