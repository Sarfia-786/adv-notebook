"""Execution service for R41-F39 (Standalone Desktop Application)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any, Optional

from apps.desktop_vault.standalone_desktop_application_adapter import (
    DesktopVaultRepository,
    compute_desktop_sla_met,
    compute_next_seq,
    compute_vault_sync_sha256,
    reconcile_ops_lww,
    validate_vault_path,
)
from apps.desktop_vault.standalone_desktop_application_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    DesktopVaultCreateRequest,
    DesktopVaultListResponse,
    DesktopVaultRunResponse,
    DesktopVaultUpdateRequest,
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


class DesktopVaultService:
    """Tenant-isolated standalone desktop application vault sync state service."""

    def __init__(self, repository: Optional[DesktopVaultRepository] = None) -> None:
        self.repository = repository or DesktopVaultRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> DesktopVaultRunResponse:
        p: dict[str, Any] = json.loads(record.payload_json)
        raw_ops = p.get("pending_ops")
        ops_list: list[dict[str, Any]] = (
            list(raw_ops) if isinstance(raw_ops, list) else []
        )
        raw_merged = p.get("merged_state")
        merged_state: list[dict[str, Any]] = (
            list(raw_merged) if isinstance(raw_merged, list) else ops_list
        )
        pending_ops_count = (
            len(merged_state) if merged_state else int(p.get("pending_ops_count", 0))
        )
        return DesktopVaultRunResponse(
            schema_version=CONTRACT_VERSION,
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=record.status,
            version=record.version,
            audit_checksum=record.audit_checksum,
            device_id=str(p.get("device_id", "")),
            os_platform=str(p.get("os_platform", "macos")),
            last_seq=int(p.get("last_seq", 0)),
            next_seq=int(p.get("next_seq", 0)),
            pending_ops_count=pending_ops_count,
            conflicts_resolved=int(p.get("conflicts_resolved", 0)),
            merged_state=merged_state,
            air_gapped_mode=bool(p.get("air_gapped_mode", True)),
            keychain_backed=bool(p.get("keychain_backed", True)),
            cold_launch_ms=float(p.get("cold_launch_ms", 0.0)),
            idle_ram_mb=float(p.get("idle_ram_mb", 0.0)),
            desktop_sla_met=bool(p.get("desktop_sla_met", False)),
            vault_sync_sha256=str(p.get("vault_sync_sha256", "")),
            replayed=replayed,
            degraded=record.tenant_id in self.repository.degraded_tenants,
            latency_ms=round(latency_ms, 3),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    async def create_sync_state(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        request: DesktopVaultCreateRequest,
    ) -> tuple[DesktopVaultRunResponse, bool]:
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
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier desktop vault sync state."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        raw_ops_dump: list[dict[str, Any]] = []
        for op in request.pending_ops:
            clean_path = validate_vault_path(op.vault_path)
            op_dict = op.model_dump()
            op_dict["vault_path"] = clean_path
            raw_ops_dump.append(op_dict)

        merged_state, conflicts_resolved = reconcile_ops_lww([], raw_ops_dump)
        next_seq = compute_next_seq(last_seq=request.last_seq, ops=request.pending_ops)
        desktop_sla_met = compute_desktop_sla_met(
            cold_launch_ms=request.cold_launch_ms,
            idle_ram_mb=request.idle_ram_mb,
        )
        vault_sync_sha256 = compute_vault_sync_sha256(
            tenant_id=tenant_id,
            device_id=request.device_id,
            os_platform=request.os_platform,
            next_seq=next_seq,
            air_gapped_mode=request.air_gapped_mode,
            keychain_backed=request.keychain_backed,
            pending_ops=merged_state,
        )
        status: str = "synced" if desktop_sla_met else "offline"
        run_id = f"f39-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        payload_obj: dict[str, Any] = {
            "device_id": request.device_id,
            "os_platform": request.os_platform,
            "last_seq": request.last_seq,
            "next_seq": next_seq,
            "pending_ops": merged_state,
            "merged_state": merged_state,
            "conflicts_resolved": conflicts_resolved,
            "pending_ops_count": len(merged_state),
            "air_gapped_mode": request.air_gapped_mode,
            "keychain_backed": request.keychain_backed,
            "cold_launch_ms": request.cold_launch_ms,
            "idle_ram_mb": request.idle_ram_mb,
            "desktop_sla_met": desktop_sla_met,
            "vault_sync_sha256": vault_sync_sha256,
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
            units=max(1, len(merged_state)),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                record, replayed=False, latency_ms=(time.perf_counter() - t0) * 1000.0
            ),
            False,
        )

    async def list_sync_states(
        self,
        *,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        status: Optional[str] = None,
    ) -> DesktopVaultListResponse:
        rows = await self.repository.list_by_tenant(
            tenant_id, limit=min(max(limit, 1), 200), offset=max(offset, 0)
        )
        return DesktopVaultListResponse(
            schema_version=CONTRACT_VERSION,
            items=[self._to_response(r) for r in rows],
            total=len(rows),
            degraded=tenant_id in self.repository.degraded_tenants,
        )

    async def get_sync_state(
        self, *, tenant_id: str, run_id: str
    ) -> DesktopVaultRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Desktop vault sync state '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_sync_state(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: DesktopVaultUpdateRequest,
    ) -> DesktopVaultRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Desktop vault sync state '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        raw_ops = payload.get("pending_ops")
        existing_ops: list[dict[str, Any]] = (
            list(raw_ops) if isinstance(raw_ops, list) else []
        )
        incoming_ops: list[dict[str, Any]] = []
        for op in request.add_ops:
            clean_path = validate_vault_path(op.vault_path)
            op_dict = op.model_dump()
            op_dict["vault_path"] = clean_path
            incoming_ops.append(op_dict)

        merged_state, delta_conflicts = reconcile_ops_lww(existing_ops, incoming_ops)
        total_conflicts = int(payload.get("conflicts_resolved", 0)) + delta_conflicts

        current_seq = int(payload.get("next_seq", payload.get("last_seq", 0)))
        next_seq = compute_next_seq(last_seq=current_seq, ops=request.add_ops)
        air_gapped_mode = (
            request.air_gapped_mode
            if request.air_gapped_mode is not None
            else bool(payload.get("air_gapped_mode", True))
        )
        keychain_backed = bool(payload.get("keychain_backed", True))
        cold_launch_ms = float(payload.get("cold_launch_ms", 0.0))
        idle_ram_mb = float(payload.get("idle_ram_mb", 0.0))
        desktop_sla_met = compute_desktop_sla_met(
            cold_launch_ms=cold_launch_ms,
            idle_ram_mb=idle_ram_mb,
        )
        vault_sync_sha256 = compute_vault_sync_sha256(
            tenant_id=tenant_id,
            device_id=str(payload.get("device_id", "")),
            os_platform=str(payload.get("os_platform", "macos")),
            next_seq=next_seq,
            air_gapped_mode=air_gapped_mode,
            keychain_backed=keychain_backed,
            pending_ops=merged_state,
        )

        payload["next_seq"] = next_seq
        payload["pending_ops"] = merged_state
        payload["merged_state"] = merged_state
        payload["conflicts_resolved"] = total_conflicts
        payload["pending_ops_count"] = len(merged_state)
        payload["air_gapped_mode"] = air_gapped_mode
        payload["desktop_sla_met"] = desktop_sla_met
        payload["vault_sync_sha256"] = vault_sync_sha256

        next_status: str = (
            request.status_override
            if request.status_override is not None
            else ("synced" if desktop_sla_met else "offline")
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

    async def delete_sync_state(self, *, tenant_id: str, run_id: str) -> dict[str, Any]:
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
            raise NotFoundError(f"Desktop vault sync state '{run_id}' not found.")
        payload: dict[str, Any] = json.loads(record.payload_json)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "vault.sync_advanced",
                {
                    "run_id": record.id,
                    "device_id": payload.get("device_id"),
                    "os_platform": payload.get("os_platform"),
                    "next_seq": payload.get("next_seq"),
                    "pending_ops_count": payload.get("pending_ops_count"),
                    "conflicts_resolved": payload.get("conflicts_resolved", 0),
                    "air_gapped_mode": payload.get("air_gapped_mode"),
                    "vault_sync_sha256": payload.get("vault_sync_sha256"),
                },
            ),
            (
                "desktop.sla_evaluated",
                {
                    "run_id": record.id,
                    "cold_launch_ms": payload.get("cold_launch_ms"),
                    "idle_ram_mb": payload.get("idle_ram_mb"),
                    "desktop_sla_met": payload.get("desktop_sla_met"),
                    "keychain_backed": payload.get("keychain_backed"),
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


_SERVICE_INSTANCE: Optional[DesktopVaultService] = None


def get_desktop_vault_service() -> DesktopVaultService:
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        _SERVICE_INSTANCE = DesktopVaultService()
    return _SERVICE_INSTANCE


def reset_desktop_vault_service() -> None:
    global _SERVICE_INSTANCE
    _SERVICE_INSTANCE = None
