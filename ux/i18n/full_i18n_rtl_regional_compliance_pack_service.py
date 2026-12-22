"""Execution service for R41-F33 (Full i18n, RTL & Regional Compliance Pack)."""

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
from open_notebook.exceptions import ConflictError, InvalidInputError, NotFoundError
from ux.i18n.full_i18n_rtl_regional_compliance_pack_adapter import (
    I18nComplianceRepository,
    measure_bundle,
)
from ux.i18n.full_i18n_rtl_regional_compliance_pack_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    I18nBundleCreateRequest,
    I18nBundleListResponse,
    I18nBundleRunResponse,
    I18nBundleUpdateRequest,
    TextDirection,
)


class I18nComplianceService:
    """Tenant-isolated i18n override bundle, RTL detection & regional compliance service."""

    def __init__(self, repository: Optional[I18nComplianceRepository] = None) -> None:
        self.repository = repository or I18nComplianceRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> I18nBundleRunResponse:
        p = json.loads(record.payload_json)
        raw_dir = p.get("text_direction", "ltr")
        text_direction: TextDirection = "rtl" if raw_dir == "rtl" else "ltr"
        raw_warnings = p.get("compliance_warnings", [])
        compliance_warnings = (
            [str(w) for w in raw_warnings] if isinstance(raw_warnings, list) else []
        )
        return I18nBundleRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            locale=str(p.get("locale", "")),
            fallback_locale=str(p.get("fallback_locale", "en-US")),
            compliance_regime=str(p.get("compliance_regime", "global")),
            text_direction=text_direction,
            message_count=int(p.get("message_count", 0)),
            icu_placeholder_count=int(p.get("icu_placeholder_count", 0)),
            gzip_bytes=int(p.get("gzip_bytes", 0)),
            size_sla_met=bool(p.get("size_sla_met", False)),
            bundle_sha256=str(p.get("bundle_sha256", "")),
            compliance_warnings=compliance_warnings,
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_bundle(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: I18nBundleCreateRequest,
    ) -> tuple[I18nBundleRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier i18n bundle."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        (
            text_direction,
            message_count,
            icu_placeholder_count,
            gzip_bytes,
            size_sla_met,
            bundle_sha256,
            compliance_warnings,
        ) = measure_bundle(
            locale=request.locale,
            fallback_locale=request.fallback_locale,
            compliance_regime=request.compliance_regime,
            messages=request.messages,
        )
        status: str = "compiled"
        run_id = f"f33-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "locale": request.locale,
            "fallback_locale": request.fallback_locale,
            "compliance_regime": request.compliance_regime,
            "messages": dict(request.messages),
            "text_direction": text_direction,
            "message_count": message_count,
            "icu_placeholder_count": icu_placeholder_count,
            "gzip_bytes": gzip_bytes,
            "size_sla_met": size_sla_met,
            "bundle_sha256": bundle_sha256,
            "compliance_warnings": compliance_warnings,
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
            units=max(1, message_count),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_bundles(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> I18nBundleListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return I18nBundleListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_bundle(self, *, tenant_id: str, run_id: str) -> I18nBundleRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"i18n bundle '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_bundle(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: I18nBundleUpdateRequest,
    ) -> I18nBundleRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"i18n bundle '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        raw_messages = payload.get("messages", {})
        merged_messages: dict[str, str] = (
            {str(k): str(v) for k, v in raw_messages.items()}
            if isinstance(raw_messages, dict)
            else {}
        )
        if request.override_messages:
            merged_messages.update(request.override_messages)
        if request.compliance_regime is not None:
            payload["compliance_regime"] = request.compliance_regime

        locale = str(payload.get("locale", ""))
        fallback_locale = str(payload.get("fallback_locale", "en-US"))
        compliance_regime = str(payload.get("compliance_regime", "global"))

        (
            text_direction,
            message_count,
            icu_placeholder_count,
            gzip_bytes,
            size_sla_met,
            bundle_sha256,
            compliance_warnings,
        ) = measure_bundle(
            locale=locale,
            fallback_locale=fallback_locale,
            compliance_regime=compliance_regime,
            messages=merged_messages,
        )
        payload["messages"] = merged_messages
        payload["text_direction"] = text_direction
        payload["message_count"] = message_count
        payload["icu_placeholder_count"] = icu_placeholder_count
        payload["gzip_bytes"] = gzip_bytes
        payload["size_sla_met"] = size_sla_met
        payload["bundle_sha256"] = bundle_sha256
        payload["compliance_warnings"] = compliance_warnings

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

    async def delete_bundle(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"i18n bundle '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "i18n.compiled",
                {
                    "run_id": record.id,
                    "locale": payload.get("locale"),
                    "text_direction": payload.get("text_direction"),
                    "compliance_regime": payload.get("compliance_regime"),
                    "icu_placeholder_count": payload.get("icu_placeholder_count"),
                },
            ),
            (
                "i18n.measured",
                {
                    "run_id": record.id,
                    "gzip_bytes": payload.get("gzip_bytes"),
                    "size_sla_met": payload.get("size_sla_met"),
                    "bundle_sha256": payload.get("bundle_sha256"),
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


_SERVICE_INSTANCE: Optional[I18nComplianceService] = None


def get_i18n_compliance_service() -> I18nComplianceService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = I18nComplianceService()
    return _SERVICE_INSTANCE


def reset_i18n_compliance_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
