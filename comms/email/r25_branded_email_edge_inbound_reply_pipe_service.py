"""Execution service for R41-F26 (R25 Branded Email Edge & Inbound Reply Pipe)."""

from __future__ import annotations

import hmac
import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from comms.email.r25_branded_email_edge_inbound_reply_pipe_adapter import (
    EmailEdgeRepository,
    compute_dkim_signature,
    compute_inbound_reply_token,
    validate_recipient_email,
    validate_reply_webhook_url,
)
from comms.email.r25_branded_email_edge_inbound_reply_pipe_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    EmailEdgeCreateRequest,
    EmailEdgeInboundRequest,
    EmailEdgeInboundResponse,
    EmailEdgeListResponse,
    EmailEdgeRunResponse,
    EmailEdgeUpdateRequest,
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


class EmailEdgeService:
    """Tenant-isolated DKIM/MTA-STS email relay and inbound reply pipe service."""

    def __init__(self, repository: Optional[EmailEdgeRepository] = None) -> None:
        self.repository = repository or EmailEdgeRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> EmailEdgeRunResponse:
        p = json.loads(record.payload_json)
        return EmailEdgeRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            sender_domain=str(p.get("sender_domain", "")),
            recipient_email=str(p.get("recipient_email", "")),
            subject=str(p.get("subject", "")),
            dkim_selector=str(p.get("dkim_selector", "s2026")),
            mta_sts_mode=str(p.get("mta_sts_mode", "enforce")),
            dkim_signature_sha256=str(p.get("dkim_signature_sha256", "")),
            body_sha256=str(p.get("body_sha256", "")),
            inbound_reply_token=str(p.get("inbound_reply_token", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_dispatch(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: EmailEdgeCreateRequest,
    ) -> tuple[EmailEdgeRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_recipient = validate_recipient_email(request.recipient_email)
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        clean_webhook: Optional[str] = None
        if request.reply_webhook_url:
            clean_webhook = validate_reply_webhook_url(request.reply_webhook_url)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier email dispatch."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        run_id = f"f26-{uuid.uuid4().hex[:16]}"
        body_digest = sha256_hex(request.body_text)
        dkim_sig = compute_dkim_signature(
            tenant_id=tenant_id,
            sender_domain=request.sender_domain,
            recipient_email=clean_recipient,
            subject=request.subject,
            body_sha256=body_digest,
            dkim_selector=request.dkim_selector,
        )
        reply_token = compute_inbound_reply_token(tenant_id=tenant_id, run_id=run_id)
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "sender_domain": request.sender_domain.lower(),
            "recipient_email": clean_recipient.lower(),
            "subject": request.subject,
            "dkim_selector": request.dkim_selector,
            "mta_sts_mode": request.mta_sts_mode,
            "reply_webhook_url": clean_webhook,
            "body_sha256": body_digest,
            "dkim_signature_sha256": dkim_sig,
            "inbound_reply_token": reply_token,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status="enqueued",
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        record = PersistedFeatureRecord(
            id=run_id,
            tenant_id=tenant_id,
            idempotency_key=clean_key,
            request_fingerprint=fingerprint,
            status="enqueued",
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

    async def verify_inbound_reply(
        self,
        *,
        tenant_id: str,
        request: EmailEdgeInboundRequest,
    ) -> EmailEdgeInboundResponse:
        provided_token = request.inbound_reply_token.strip()
        if not provided_token:
            raise InvalidInputError("inbound_reply_token is required.")
        rows = await self.repository.list_by_tenant(tenant_id, limit=200, offset=0)
        for record in rows:
            payload = json.loads(record.payload_json)
            stored_token = str(payload.get("inbound_reply_token", ""))
            if stored_token and hmac.compare_digest(stored_token, provided_token):
                return EmailEdgeInboundResponse(
                    schema_version=CONTRACT_VERSION,
                    matched_dispatch_id=record.id,
                    tenant_id=record.tenant_id,
                    inbound_reply_token=stored_token,
                    status=record.status,
                    verified=True,
                )
        raise NotFoundError("No matching email dispatch found for inbound_reply_token.")

    async def list_dispatches(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> EmailEdgeListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return EmailEdgeListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_dispatch(
        self, *, tenant_id: str, run_id: str
    ) -> EmailEdgeRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Email dispatch '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_dispatch(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: EmailEdgeUpdateRequest,
    ) -> EmailEdgeRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Email dispatch '{run_id}' not found.")

        payload = json.loads(existing.payload_json)
        if request.mta_sts_mode is not None:
            payload["mta_sts_mode"] = request.mta_sts_mode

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

    async def delete_dispatch(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Email dispatch '{run_id}' not found.")
        payload = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "dkim.signed",
                {
                    "run_id": record.id,
                    "dkim_selector": payload.get("dkim_selector"),
                    "mta_sts_mode": payload.get("mta_sts_mode"),
                },
            ),
            (
                "relay.enqueued",
                {
                    "run_id": record.id,
                    "status": record.status,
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


_SERVICE_INSTANCE: Optional[EmailEdgeService] = None


def get_email_edge_service() -> EmailEdgeService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = EmailEdgeService()
    return _SERVICE_INSTANCE


def reset_email_edge_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
