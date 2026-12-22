"""Service orchestration for R41-F62: Executive Briefing Memo & Redlined Policy Brief Builder."""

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
from research.executive_memo.executive_memo_adapter import (
    ExecutiveMemoRepository,
    build_executive_policy_memo,
)
from research.executive_memo.executive_memo_schema import (
    FEATURE_ID,
    SCHEMA_VERSION,
    ExecutiveMemoBuildRequest,
    ExecutiveMemoBuildResponse,
    ExecutiveMemoCreateRequest,
    ExecutiveMemoListResponse,
    ExecutiveMemoRunResponse,
    ExecutiveMemoUpdateRequest,
)


class ExecutiveMemoService:
    """Orchestrates CRUD, memo build/redline, SSE streaming, and health for R41-F62."""

    def __init__(self, repository: Optional[ExecutiveMemoRepository] = None) -> None:
        self.repository = repository or ExecutiveMemoRepository()
        self.spans = OtelSpanRingBuffer()

    def _to_response(
        self,
        rec: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        degraded: bool = False,
        latency_ms: float = 0.0,
    ) -> ExecutiveMemoRunResponse:
        data: dict[str, Any] = json.loads(rec.payload_json or "{}")
        return ExecutiveMemoRunResponse(
            schema_version=SCHEMA_VERSION,
            feature_id=FEATURE_ID,
            id=rec.id,
            tenant_id=rec.tenant_id,
            idempotency_key=rec.idempotency_key,
            status=rec.status,
            version=rec.version,
            title=str(data.get("title", "")),
            word_count=int(data.get("word_count", 0)),
            citation_density=float(data.get("citation_density", 0.0)),
            watermark_text=str(data.get("watermark_text", "DRAFT - CONFIDENTIAL")),
            draft_locked=bool(data.get("draft_locked", False)),
            audit_checksum=rec.audit_checksum,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            replayed=replayed,
            degraded=degraded,
            latency_ms=round(latency_ms, 3),
        )

    async def create_memo(
        self,
        *,
        tenant_id: str,
        request: ExecutiveMemoCreateRequest,
        idempotency_key: Optional[str] = None,
    ) -> ExecutiveMemoRunResponse:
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

        run_id = f"memo-{uuid.uuid4().hex[:12]}"
        built = build_executive_policy_memo(
            run_id=run_id,
            tenant_id=tenant_id,
            title=request.title,
            executive_summary=request.executive_summary,
            key_recommendations=request.key_recommendations,
            source_ids=request.source_ids,
            word_cap=request.word_cap,
            watermark_text=request.watermark_text,
        )
        payload = {
            "title": request.title,
            "word_count": built["word_count"],
            "citation_density": built["citation_density"],
            "watermark_text": request.watermark_text,
            "draft_locked": request.draft_locked,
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
            audit_checksum=built["memo_sha256"],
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
        self.spans.emit("r41_f62.create_memo", {"tenant_id": tenant_id}, dt)
        return self._to_response(
            rec,
            replayed=False,
            degraded=tenant_id in self.repository.degraded_tenants,
            latency_ms=dt,
        )

    async def list_memos(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> ExecutiveMemoListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=limit, offset=offset, status=status
        )
        total = await self.repository.count_by_tenant(tenant_id, status=status)
        return ExecutiveMemoListResponse(
            items=[self._to_response(r) for r in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_memo(
        self, *, tenant_id: str, run_id: str
    ) -> ExecutiveMemoRunResponse:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Executive memo '{run_id}' not found.")
        return self._to_response(rec)

    async def update_memo(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: ExecutiveMemoUpdateRequest,
    ) -> ExecutiveMemoRunResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Executive memo '{run_id}' not found.")
        next_status = request.status_override or existing.status
        validate_status_transition(existing.status, next_status)
        payload: dict[str, Any] = json.loads(existing.payload_json or "{}")
        if payload.get("draft_locked") and request.title is not None:
            raise ConflictError("Cannot edit title while memo draft is locked.")
        if request.title is not None:
            payload["title"] = request.title
        if request.draft_locked is not None:
            payload["draft_locked"] = request.draft_locked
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

    async def delete_memo(self, *, tenant_id: str, run_id: str) -> bool:
        deleted = await self.repository.soft_delete_cascade(tenant_id, run_id)
        if not deleted:
            raise NotFoundError(f"Executive memo '{run_id}' not found.")
        return True

    async def build_memo(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: ExecutiveMemoBuildRequest,
    ) -> ExecutiveMemoBuildResponse:
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Executive memo '{run_id}' not found.")
        result = build_executive_policy_memo(
            run_id=run_id,
            tenant_id=tenant_id,
            title=request.title,
            executive_summary=request.executive_summary,
            key_recommendations=request.key_recommendations,
            source_ids=request.source_ids,
            word_cap=request.word_cap,
            watermark_text=request.watermark_text,
            previous_draft=request.previous_draft,
        )
        return ExecutiveMemoBuildResponse.model_validate(result)

    async def stream_events(self, *, tenant_id: str, run_id: str) -> AsyncIterator[str]:
        rec = await self.repository.get_by_id(tenant_id, run_id)
        if rec is None:
            raise NotFoundError(f"Executive memo '{run_id}' not found.")
        env = CloudEventEnvelope(
            source=f"adv-notebook/{FEATURE_ID.lower()}",
            type="adv_notebook.executive_memo.built",
            subject=run_id,
            tenant_id=tenant_id,
            data={"run_id": run_id, "status": rec.status, "version": rec.version},
        )
        yield env.to_sse_frame()


_service_singleton: Optional[ExecutiveMemoService] = None


def get_executive_memo_service() -> ExecutiveMemoService:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = ExecutiveMemoService()
    return _service_singleton
