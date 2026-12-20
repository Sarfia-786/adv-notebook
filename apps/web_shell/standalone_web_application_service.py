"""Execution service for R41-F38 (Standalone Web Application)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from apps.web_shell.standalone_web_application_adapter import (
    StandaloneWebAppRepository,
    compute_cwv_sla_met,
    compute_session_digest,
    verify_web_shell_manifest,
)
from apps.web_shell.standalone_web_application_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    WebManifestVerifyRequest,
    WebManifestVerifyResponse,
    WebSessionCreateRequest,
    WebSessionListResponse,
    WebSessionRunResponse,
    WebSessionUpdateRequest,
)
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


class StandaloneWebAppService:
    """Tenant-isolated standalone web application session bootstrap & CWV service."""

    def __init__(self, repository: Optional[StandaloneWebAppRepository] = None) -> None:
        self.repository = repository or StandaloneWebAppRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> WebSessionRunResponse:
        p = json.loads(record.payload_json)
        raw_prefs = p.get("prefs", {})
        prefs: dict[str, str] = (
            {str(k): str(v) for k, v in raw_prefs.items()}
            if isinstance(raw_prefs, dict)
            else {}
        )
        return WebSessionRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            user_id=str(p.get("user_id", "")),
            active_route=str(p.get("active_route", "/notebooks")),
            theme_token=str(p.get("theme_token", "dtcg-dark")),
            lcp_ms=float(p.get("lcp_ms", 680.0)),
            cls_score=float(p.get("cls_score", 0.02)),
            inp_ms=float(p.get("inp_ms", 48.0)),
            cwv_sla_met=bool(p.get("cwv_sla_met", False)),
            standalone_mode=bool(p.get("standalone_mode", True)),
            prefs=prefs,
            session_digest_sha256=str(p.get("session_digest_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_session(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: WebSessionCreateRequest,
    ) -> tuple[WebSessionRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier web session."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        cwv_sla_met = compute_cwv_sla_met(
            lcp_ms=request.lcp_ms,
            cls_score=request.cls_score,
            inp_ms=request.inp_ms,
        )
        session_digest = compute_session_digest(
            tenant_id=tenant_id,
            user_id=request.user_id,
            active_route=request.active_route,
            theme_token=request.theme_token,
            standalone_mode=request.standalone_mode,
            prefs=request.prefs,
        )
        status: str = "active" if cwv_sla_met else "degraded"
        run_id = f"f38-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "user_id": request.user_id,
            "active_route": request.active_route,
            "theme_token": request.theme_token,
            "lcp_ms": request.lcp_ms,
            "cls_score": request.cls_score,
            "inp_ms": request.inp_ms,
            "cwv_sla_met": cwv_sla_met,
            "standalone_mode": request.standalone_mode,
            "prefs": request.prefs,
            "session_digest_sha256": session_digest,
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
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status=status,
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

    async def list_sessions(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> WebSessionListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return WebSessionListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_session(
        self, *, tenant_id: str, run_id: str
    ) -> WebSessionRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Web session '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_session(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: WebSessionUpdateRequest,
    ) -> WebSessionRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Web session '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        if request.active_route is not None:
            payload["active_route"] = request.active_route
        if request.theme_token is not None:
            payload["theme_token"] = request.theme_token
        if request.prefs is not None:
            payload["prefs"] = request.prefs

        raw_prefs = payload.get("prefs", {})
        prefs: dict[str, str] = (
            {str(k): str(v) for k, v in raw_prefs.items()}
            if isinstance(raw_prefs, dict)
            else {}
        )
        cwv_sla_met = compute_cwv_sla_met(
            lcp_ms=float(payload.get("lcp_ms", 680.0)),
            cls_score=float(payload.get("cls_score", 0.02)),
            inp_ms=float(payload.get("inp_ms", 48.0)),
        )
        payload["cwv_sla_met"] = cwv_sla_met
        payload["session_digest_sha256"] = compute_session_digest(
            tenant_id=tenant_id,
            user_id=str(payload.get("user_id", "")),
            active_route=str(payload.get("active_route", "/notebooks")),
            theme_token=str(payload.get("theme_token", "dtcg-dark")),
            standalone_mode=bool(payload.get("standalone_mode", True)),
            prefs=prefs,
        )

        next_status: str = (
            request.status_override
            if request.status_override is not None
            else ("active" if cwv_sla_met else "degraded")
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

    async def delete_session(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "deleted": True,
            "id": run_id,
            "tenant_id": tenant_id,
            "usage_refunded": False,
        }

    async def verify_manifest(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: WebManifestVerifyRequest,
    ) -> WebManifestVerifyResponse:
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Web session '{run_id}' not found.")
        result = verify_web_shell_manifest(
            run_id=record.id,
            tenant_id=tenant_id,
            assets=request.assets,
            connect_src=request.connect_src,
            script_nonce=request.script_nonce,
        )
        return WebManifestVerifyResponse(**result)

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
            raise NotFoundError(f"Web session '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "webshell.bootstrapped",
                {
                    "run_id": record.id,
                    "user_id": payload.get("user_id"),
                    "active_route": payload.get("active_route"),
                    "theme_token": payload.get("theme_token"),
                    "standalone_mode": payload.get("standalone_mode"),
                },
            ),
            (
                "cwv.evaluated",
                {
                    "run_id": record.id,
                    "lcp_ms": payload.get("lcp_ms"),
                    "cls_score": payload.get("cls_score"),
                    "inp_ms": payload.get("inp_ms"),
                    "cwv_sla_met": payload.get("cwv_sla_met"),
                    "session_digest_sha256": payload.get("session_digest_sha256"),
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


_SERVICE_INSTANCE: Optional[StandaloneWebAppService] = None


def get_standalone_web_service() -> StandaloneWebAppService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = StandaloneWebAppService()
    return _SERVICE_INSTANCE


def reset_standalone_web_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
