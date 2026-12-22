"""Production service layer for R41-F05: R10 Local Audio/Meeting Ingestion."""

from __future__ import annotations

import json
import math
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from core.prod_kernel import (
    GENESIS_CHECKSUM,
    SCHEMA_VERSION,
    CloudEventEnvelope,
    PersistedFeatureRecord,
    canonical_json,
    compute_audit_checksum,
    sha256_hex,
    utc_now_iso,
)
from core.r10.r10_local_audio_meeting_ingestion_adapter import (
    AudioIngestionRepository,
    evaluate_policy_dag,
    verify_audio_signature,
)
from core.r10.r10_local_audio_meeting_ingestion_schema import (
    CANONICAL_ROUTE,
    ENTITY_TABLE,
    EVENT_TYPE,
    FEATURE_ID,
    AudioIngestionCreateRequest,
    AudioIngestionListResponse,
    AudioIngestionRunResponse,
    AudioIngestionUpdateRequest,
)
from open_notebook.exceptions import (
    ConflictError,
    ExternalServiceError,
    InvalidInputError,
    NotFoundError,
)


def _require_non_empty(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise InvalidInputError(f"'{field_name}' must be a non-empty string.")
    return cleaned


def _parse_payload(payload_json: str) -> dict[str, Any]:
    parsed = json.loads(payload_json)
    if not isinstance(parsed, dict):
        raise InvalidInputError("Persisted payload_json must decode to a JSON object.")
    return parsed


def _record_to_response(
    record: PersistedFeatureRecord,
    *,
    replayed: bool = False,
    degraded: bool = False,
    latency_ms: float = 0.0,
) -> AudioIngestionRunResponse:
    payload = _parse_payload(record.payload_json)
    raw_order = payload.get("topological_rule_order", [])
    order = [str(item) for item in raw_order] if isinstance(raw_order, list) else []
    return AudioIngestionRunResponse(
        schema_version=SCHEMA_VERSION,
        id=record.id,
        tenant_id=record.tenant_id,
        idempotency_key=record.idempotency_key,
        status=record.status,
        version=record.version,
        audit_checksum=record.audit_checksum,
        meeting_title=str(payload.get("meeting_title", "")),
        audio_codec=str(payload.get("audio_codec", "wav")),
        duration_seconds=float(payload.get("duration_seconds", 0.0)),
        audio_sha256=str(payload.get("audio_sha256", "")),
        signature_verified=bool(payload.get("signature_verified", False)),
        policy_decision=str(payload.get("policy_decision", "allow")),
        topological_rule_order=order,
        replayed=replayed,
        degraded=degraded,
        latency_ms=round(latency_ms, 3),
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


class AudioIngestionService:
    """Orchestrates R41-F05 audio ingestion lifecycle, policy DAG, and CloudEvents SSE."""

    def __init__(self, repository: Optional[AudioIngestionRepository] = None) -> None:
        self.repo = repository or AudioIngestionRepository()

    async def create_ingestion(
        self,
        tenant_id: str,
        request: AudioIngestionCreateRequest,
        *,
        idempotency_key: Optional[str] = None,
        allow_degraded_fallback: bool = False,
    ) -> AudioIngestionRunResponse:
        t0 = time.perf_counter()
        clean_tenant = _require_non_empty(tenant_id, "tenant_id")
        self.repo.rate_limiter.consume(clean_tenant)

        resolved_idem_key = (
            idempotency_key.strip()
            if idempotency_key is not None and idempotency_key.strip()
            else f"idem-{uuid.uuid4().hex}"
        )
        request_fingerprint = sha256_hex(
            canonical_json(request.model_dump(mode="json"))
        )

        signature_verified = verify_audio_signature(
            request.audio_sha256,
            request.ed25519_public_key_b64,
            request.ed25519_signature_b64,
            fail_closed=request.fail_closed,
        )
        topological_rule_order, policy_decision = evaluate_policy_dag(
            request.policy_dag, fail_closed=request.fail_closed
        )
        status = "quarantined" if policy_decision == "deny" else "completed"

        payload_dict: dict[str, Any] = {
            "meeting_title": request.meeting_title,
            "audio_codec": request.audio_codec,
            "duration_seconds": request.duration_seconds,
            "audio_sha256": request.audio_sha256,
            "signature_verified": signature_verified,
            "policy_decision": policy_decision,
            "topological_rule_order": topological_rule_order,
            "policy_dag": [node.model_dump(mode="json") for node in request.policy_dag],
            "fail_closed": request.fail_closed,
        }
        payload_json = canonical_json(payload_dict)

        try:
            existing = await self.repo.get_by_idempotency_key(
                clean_tenant, resolved_idem_key
            )
            if existing is not None:
                if existing.request_fingerprint != request_fingerprint:
                    raise ConflictError(
                        f"Idempotency key '{resolved_idem_key}' was already used with a different request payload."
                    )
                latency_ms = (time.perf_counter() - t0) * 1000.0
                self.repo.otel_buffer.emit(
                    "r10.audio_ingestion.create.replay",
                    {
                        "tenant_id": clean_tenant,
                        "run_id": existing.id,
                        "feature_id": FEATURE_ID,
                    },
                    duration_ms=latency_ms,
                )
                return _record_to_response(
                    existing,
                    replayed=True,
                    degraded=clean_tenant in self.repo.degraded_tenants,
                    latency_ms=latency_ms,
                )

            run_id = f"r10-{uuid.uuid4().hex[:16]}"
            now_iso = utc_now_iso()
            audit_checksum = compute_audit_checksum(
                tenant_id=clean_tenant,
                run_id=run_id,
                status=status,
                version=1,
                payload_json=payload_json,
                previous_checksum=GENESIS_CHECKSUM,
            )
            record = PersistedFeatureRecord(
                id=run_id,
                tenant_id=clean_tenant,
                idempotency_key=resolved_idem_key,
                request_fingerprint=request_fingerprint,
                status=status,
                payload_json=payload_json,
                audit_checksum=audit_checksum,
                version=1,
                deleted_at=None,
                created_at=now_iso,
                updated_at=now_iso,
            )
            persisted = await self.repo.create(record)
            usage_units = max(1, math.ceil(request.duration_seconds / 60.0))
            await self.repo.record_immutable_usage(
                tenant_id=clean_tenant,
                run_id=persisted.id,
                units=usage_units,
                idempotency_key=resolved_idem_key,
            )
            latency_ms = (time.perf_counter() - t0) * 1000.0
            self.repo.otel_buffer.emit(
                "r10.audio_ingestion.create",
                {
                    "tenant_id": clean_tenant,
                    "run_id": persisted.id,
                    "policy_decision": policy_decision,
                    "signature_verified": signature_verified,
                    "feature_id": FEATURE_ID,
                },
                duration_ms=latency_ms,
            )
            return _record_to_response(
                persisted,
                replayed=False,
                degraded=clean_tenant in self.repo.degraded_tenants,
                latency_ms=latency_ms,
            )
        except ExternalServiceError:
            if not allow_degraded_fallback:
                raise
            run_id = f"r10-degraded-{uuid.uuid4().hex[:12]}"
            now_iso = utc_now_iso()
            degraded_checksum = compute_audit_checksum(
                tenant_id=clean_tenant,
                run_id=run_id,
                status="degraded",
                version=1,
                payload_json=payload_json,
                previous_checksum=GENESIS_CHECKSUM,
            )
            latency_ms = (time.perf_counter() - t0) * 1000.0
            self.repo.otel_buffer.emit(
                "r10.audio_ingestion.create.degraded",
                {"tenant_id": clean_tenant, "run_id": run_id, "feature_id": FEATURE_ID},
                duration_ms=latency_ms,
                status="DEGRADED",
            )
            return AudioIngestionRunResponse(
                schema_version=SCHEMA_VERSION,
                id=run_id,
                tenant_id=clean_tenant,
                idempotency_key=resolved_idem_key,
                status="degraded",
                version=1,
                audit_checksum=degraded_checksum,
                meeting_title=request.meeting_title,
                audio_codec=request.audio_codec,
                duration_seconds=request.duration_seconds,
                audio_sha256=request.audio_sha256,
                signature_verified=signature_verified,
                policy_decision=policy_decision,
                topological_rule_order=topological_rule_order,
                replayed=False,
                degraded=True,
                latency_ms=round(latency_ms, 3),
                created_at=now_iso,
                updated_at=now_iso,
            )

    async def get_ingestion(
        self, tenant_id: str, run_id: str
    ) -> AudioIngestionRunResponse:
        t0 = time.perf_counter()
        clean_tenant = _require_non_empty(tenant_id, "tenant_id")
        clean_run_id = _require_non_empty(run_id, "run_id")
        self.repo.rate_limiter.consume(clean_tenant)

        record = await self.repo.get_by_id(clean_tenant, clean_run_id)
        if record is None:
            raise NotFoundError(f"Audio ingestion run '{clean_run_id}' not found.")

        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repo.otel_buffer.emit(
            "r10.audio_ingestion.get",
            {
                "tenant_id": clean_tenant,
                "run_id": clean_run_id,
                "feature_id": FEATURE_ID,
            },
            duration_ms=latency_ms,
        )
        return _record_to_response(
            record,
            degraded=clean_tenant in self.repo.degraded_tenants,
            latency_ms=latency_ms,
        )

    async def list_ingestions(
        self,
        tenant_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> AudioIngestionListResponse:
        t0 = time.perf_counter()
        clean_tenant = _require_non_empty(tenant_id, "tenant_id")
        if limit < 1 or limit > 200:
            raise InvalidInputError("'limit' must be between 1 and 200.")
        if offset < 0:
            raise InvalidInputError("'offset' must be >= 0.")
        self.repo.rate_limiter.consume(clean_tenant)

        records = await self.repo.list_by_tenant(
            clean_tenant, limit=limit, offset=offset
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0
        degraded = clean_tenant in self.repo.degraded_tenants
        items = [
            _record_to_response(rec, degraded=degraded, latency_ms=latency_ms)
            for rec in records
        ]
        self.repo.otel_buffer.emit(
            "r10.audio_ingestion.list",
            {"tenant_id": clean_tenant, "count": len(items), "feature_id": FEATURE_ID},
            duration_ms=latency_ms,
        )
        return AudioIngestionListResponse(
            schema_version=SCHEMA_VERSION,
            tenant_id=clean_tenant,
            items=items,
            total=len(items),
        )

    async def update_policy(
        self,
        tenant_id: str,
        run_id: str,
        request: AudioIngestionUpdateRequest,
    ) -> AudioIngestionRunResponse:
        t0 = time.perf_counter()
        clean_tenant = _require_non_empty(tenant_id, "tenant_id")
        clean_run_id = _require_non_empty(run_id, "run_id")
        self.repo.rate_limiter.consume(clean_tenant)

        existing = await self.repo.get_by_id(clean_tenant, clean_run_id)
        if existing is None:
            raise NotFoundError(f"Audio ingestion run '{clean_run_id}' not found.")
        if existing.version != request.expected_version:
            raise ConflictError(
                f"Optimistic lock conflict on '{clean_run_id}': "
                f"expected version {request.expected_version}, found {existing.version}."
            )

        existing_payload = _parse_payload(existing.payload_json)
        fail_closed = bool(existing_payload.get("fail_closed", True))
        topological_rule_order, policy_decision = evaluate_policy_dag(
            request.policy_dag, fail_closed=fail_closed
        )
        if request.status_override is not None:
            new_status = request.status_override
        elif policy_decision == "deny":
            new_status = "quarantined"
        else:
            new_status = "completed"

        updated_payload: dict[str, Any] = {
            **existing_payload,
            "policy_decision": policy_decision,
            "topological_rule_order": topological_rule_order,
            "policy_dag": [node.model_dump(mode="json") for node in request.policy_dag],
        }
        new_payload_json = canonical_json(updated_payload)
        next_version = existing.version + 1
        new_checksum = compute_audit_checksum(
            tenant_id=clean_tenant,
            run_id=clean_run_id,
            status=new_status,
            version=next_version,
            payload_json=new_payload_json,
            previous_checksum=existing.audit_checksum,
        )

        updated = await self.repo.update_with_optimistic_lock(
            tenant_id=clean_tenant,
            run_id=clean_run_id,
            expected_version=request.expected_version,
            status=new_status,
            payload_json=new_payload_json,
            audit_checksum=new_checksum,
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repo.otel_buffer.emit(
            "r10.audio_ingestion.update_policy",
            {
                "tenant_id": clean_tenant,
                "run_id": clean_run_id,
                "version": updated.version,
                "policy_decision": policy_decision,
                "feature_id": FEATURE_ID,
            },
            duration_ms=latency_ms,
        )
        return _record_to_response(
            updated,
            degraded=clean_tenant in self.repo.degraded_tenants,
            latency_ms=latency_ms,
        )

    async def delete_ingestion(self, tenant_id: str, run_id: str) -> dict[str, Any]:
        t0 = time.perf_counter()
        clean_tenant = _require_non_empty(tenant_id, "tenant_id")
        clean_run_id = _require_non_empty(run_id, "run_id")
        self.repo.rate_limiter.consume(clean_tenant)

        await self.repo.soft_delete_cascade(clean_tenant, clean_run_id)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        self.repo.otel_buffer.emit(
            "r10.audio_ingestion.delete",
            {
                "tenant_id": clean_tenant,
                "run_id": clean_run_id,
                "feature_id": FEATURE_ID,
            },
            duration_ms=latency_ms,
        )
        return {
            "schema_version": SCHEMA_VERSION,
            "deleted": True,
            "id": clean_run_id,
            "tenant_id": clean_tenant,
            "usage_refunded": False,
        }

    async def stream_events(
        self,
        tenant_id: str,
        *,
        run_id: Optional[str] = None,
        limit: int = 20,
    ) -> AsyncIterator[str]:
        clean_tenant = _require_non_empty(tenant_id, "tenant_id")
        self.repo.rate_limiter.consume(clean_tenant)

        if run_id is not None:
            clean_run_id = _require_non_empty(run_id, "run_id")
            record = await self.repo.get_by_id(clean_tenant, clean_run_id)
            if record is None:
                raise NotFoundError(f"Audio ingestion run '{clean_run_id}' not found.")
            records = [record]
        else:
            if limit < 1 or limit > 200:
                raise InvalidInputError("'limit' must be between 1 and 200.")
            records = await self.repo.list_by_tenant(
                clean_tenant, limit=limit, offset=0
            )

        if not records:
            idle_event = CloudEventEnvelope(
                source=CANONICAL_ROUTE,
                type=EVENT_TYPE,
                subject=f"tenant/{clean_tenant}",
                data={
                    "feature_id": FEATURE_ID,
                    "tenant_id": clean_tenant,
                    "status": "idle",
                    "items": 0,
                },
            )
            yield idle_event.to_sse_frame()
            return

        for rec in records:
            response = _record_to_response(
                rec, degraded=clean_tenant in self.repo.degraded_tenants
            )
            envelope = CloudEventEnvelope(
                source=CANONICAL_ROUTE,
                type=EVENT_TYPE,
                subject=f"{clean_tenant}/{rec.id}",
                data=response.model_dump(mode="json"),
            )
            yield envelope.to_sse_frame()

    def health_status(self, tenant_id: Optional[str] = None) -> dict[str, Any]:
        if tenant_id is not None:
            clean_tenant = _require_non_empty(tenant_id, "tenant_id")
            breaker = self.repo.breaker_for(clean_tenant)
            is_degraded = clean_tenant in self.repo.degraded_tenants
            circuit_state = breaker.state.value
        else:
            is_degraded = bool(self.repo.degraded_tenants)
            circuit_state = "degraded" if is_degraded else "closed"

        return {
            "feature_id": FEATURE_ID,
            "table_name": ENTITY_TABLE,
            "schema_version": SCHEMA_VERSION,
            "status": "degraded" if is_degraded else "healthy",
            "circuit_state": circuit_state,
            "degraded_tenants": sorted(self.repo.degraded_tenants),
            "otel_span_count": self.repo.otel_buffer.count,
            "checked_at": utc_now_iso(),
        }


_SERVICE_SINGLETON: Optional[AudioIngestionService] = None


def get_audio_ingestion_service() -> AudioIngestionService:
    """Return the process-wide `AudioIngestionService` singleton."""
    global _SERVICE_SINGLETON
    if _SERVICE_SINGLETON is None:
        _SERVICE_SINGLETON = AudioIngestionService()
    return _SERVICE_SINGLETON
