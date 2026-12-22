"""Execution service for R41-F19 (Zero-Friction Importer & Interactive Templates)."""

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
from ux.onboarding.zero_friction_importer_interactive_templates_adapter import (
    OnboardingImporterRepository,
    compute_import_manifest_checksum,
    compute_progress_pct,
    get_template_spec,
    next_stage_for,
    normalize_completed_steps,
    validate_import_source_url,
    validate_stage_transition,
)
from ux.onboarding.zero_friction_importer_interactive_templates_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    OnboardingCreateRequest,
    OnboardingListResponse,
    OnboardingRunResponse,
    OnboardingUpdateRequest,
)


class OnboardingImporterService:
    """Tenant-isolated zero-friction importer & interactive templates onboarding service."""

    def __init__(
        self, repository: Optional[OnboardingImporterRepository] = None
    ) -> None:
        self.repository = repository or OnboardingImporterRepository()

    def _to_response(
        self,
        record: PersistedFeatureRecord,
        *,
        replayed: bool = False,
        latency_ms: float = 0.0,
    ) -> OnboardingRunResponse:
        payload: dict[str, Any] = json.loads(record.payload_json)
        raw_url = payload.get("import_source_url")
        import_source_url = str(raw_url) if raw_url is not None else None
        raw_sections = payload.get("template_sections", [])
        template_sections = (
            [str(s) for s in raw_sections] if isinstance(raw_sections, list) else []
        )
        raw_steps = payload.get("completed_steps", [])
        completed_steps = (
            [str(s) for s in raw_steps] if isinstance(raw_steps, list) else ["welcome"]
        )
        stage = record.status
        return OnboardingRunResponse(
            schema_version=str(payload.get("schema_version", CONTRACT_VERSION)),
            id=record.id,
            tenant_id=record.tenant_id,
            idempotency_key=record.idempotency_key,
            status=stage,
            version=record.version,
            audit_checksum=record.audit_checksum,
            workspace_name=str(payload.get("workspace_name", "")),
            stage=stage,
            next_stage=next_stage_for(stage),
            progress_pct=compute_progress_pct(stage),
            template_id=str(payload.get("template_id", "")),
            template_title=str(payload.get("template_title", "")),
            template_sections=template_sections,
            import_source_type=str(payload.get("import_source_type", "")),
            import_source_url=import_source_url,
            item_count=int(payload.get("item_count", 1)),
            completed_steps=completed_steps,
            manifest_checksum=str(payload.get("manifest_checksum", "")),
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
        request: OnboardingCreateRequest,
    ) -> tuple[OnboardingRunResponse, bool]:
        t0 = time.perf_counter()
        if not idempotency_key or not idempotency_key.strip():
            raise InvalidInputError("Idempotency-Key header is required.")
        clean_key = idempotency_key.strip()
        self.repository.rate_limiter.consume(tenant_id, cost=1.0)

        validated_url = validate_import_source_url(request.import_source_url)
        template_spec = get_template_spec(request.template_id)

        fingerprint = sha256_hex(canonical_json(request.model_dump()))
        existing = await self.repository.get_by_idempotency_key(tenant_id, clean_key)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ConflictError(
                    f"Idempotency-Key '{clean_key}' conflicts with an earlier onboarding session."
                )
            return (
                self._to_response(
                    existing,
                    replayed=True,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                ),
                True,
            )

        completed_steps = normalize_completed_steps(request.completed_steps)
        manifest_checksum = compute_import_manifest_checksum(
            workspace_name=request.workspace_name,
            template_id=request.template_id,
            import_source_type=request.import_source_type,
            import_source_url=validated_url,
            item_count=request.item_count,
            completed_steps=completed_steps,
        )
        run_id = f"f19-{uuid.uuid4().hex[:16]}"
        now = utc_now_iso()
        initial_status = "welcome"
        payload_obj: dict[str, Any] = {
            "schema_version": request.schema_version,
            "workspace_name": request.workspace_name,
            "template_id": request.template_id,
            "template_title": str(template_spec["title"]),
            "template_sections": list(template_spec["sections"]),
            "import_source_type": request.import_source_type,
            "import_source_url": validated_url,
            "item_count": request.item_count,
            "completed_steps": completed_steps,
            "manifest_checksum": manifest_checksum,
            "metadata": request.metadata,
        }
        payload_json = canonical_json(payload_obj)
        checksum = compute_audit_checksum(
            tenant_id=tenant_id,
            run_id=run_id,
            status=initial_status,
            version=1,
            payload_json=payload_json,
            previous_checksum=GENESIS_CHECKSUM,
        )
        saved = await self.repository.create(
            PersistedFeatureRecord(
                id=run_id,
                tenant_id=tenant_id,
                idempotency_key=clean_key,
                request_fingerprint=fingerprint,
                status=initial_status,
                payload_json=payload_json,
                audit_checksum=checksum,
                version=1,
                created_at=now,
                updated_at=now,
            )
        )
        await self.repository.record_immutable_usage(
            tenant_id=tenant_id,
            run_id=saved.id,
            units=max(1, request.item_count),
            idempotency_key=clean_key,
        )
        return (
            self._to_response(
                saved,
                replayed=False,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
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
    ) -> OnboardingListResponse:
        t0 = time.perf_counter()
        records = await self.repository.list_by_tenant(
            tenant_id,
            limit=min(max(limit, 1), 200),
            offset=max(offset, 0),
            status=status,
        )
        total_count = await self.repository.count_by_tenant(tenant_id, status=status)
        elapsed = (time.perf_counter() - t0) * 1000.0
        items = [self._to_response(r, latency_ms=elapsed) for r in records]
        return OnboardingListResponse(
            schema_version=CONTRACT_VERSION,
            tenant_id=tenant_id,
            items=items,
            total=total_count,
        )

    async def get_session(
        self, *, tenant_id: str, run_id: str
    ) -> OnboardingRunResponse:
        t0 = time.perf_counter()
        record = await self.repository.get_by_id(tenant_id, run_id)
        if record is None:
            raise NotFoundError(f"Onboarding session '{run_id}' not found.")
        return self._to_response(record, latency_ms=(time.perf_counter() - t0) * 1000.0)

    async def update_session(
        self,
        *,
        tenant_id: str,
        run_id: str,
        request: OnboardingUpdateRequest,
    ) -> OnboardingRunResponse:
        t0 = time.perf_counter()
        existing = await self.repository.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Onboarding session '{run_id}' not found.")

        payload: dict[str, Any] = json.loads(existing.payload_json)
        raw_steps = payload.get("completed_steps", [])
        current_steps: list[str] = (
            [str(s) for s in raw_steps] if isinstance(raw_steps, list) else ["welcome"]
        )
        merged_steps = normalize_completed_steps(
            current_steps + list(request.add_completed_steps)
        )

        if request.apply_template_id is not None:
            template_spec = get_template_spec(request.apply_template_id)
            payload["template_id"] = request.apply_template_id
            payload["template_title"] = str(template_spec["title"])
            payload["template_sections"] = list(template_spec["sections"])

        next_status: str
        if request.advance_to_stage is not None:
            next_status = validate_stage_transition(
                existing.status, request.advance_to_stage
            )
            if next_status not in merged_steps:
                merged_steps.append(next_status)
        else:
            next_status = existing.status

        raw_url = payload.get("import_source_url")
        import_source_url = str(raw_url) if raw_url is not None else None
        payload["completed_steps"] = merged_steps
        payload["manifest_checksum"] = compute_import_manifest_checksum(
            workspace_name=str(payload.get("workspace_name", "")),
            template_id=str(payload.get("template_id", "")),
            import_source_type=str(payload.get("import_source_type", "")),
            import_source_url=import_source_url,
            item_count=int(payload.get("item_count", 1)),
            completed_steps=merged_steps,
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
        """Soft-delete session ONLY; NEVER refunds immutable usage."""
        await self.repository.soft_delete_cascade(tenant_id, run_id)
        return {
            "schema_version": CONTRACT_VERSION,
            "id": run_id,
            "tenant_id": tenant_id,
            "deleted": True,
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
        run = await self.get_session(tenant_id=tenant_id, run_id=run_id)
        stages: list[tuple[str, dict[str, Any]]] = [
            (
                "onboarding.source_validated",
                {
                    "workspace_name": run.workspace_name,
                    "import_source_type": run.import_source_type,
                    "import_source_url": run.import_source_url,
                    "item_count": run.item_count,
                    "manifest_checksum": run.manifest_checksum,
                },
            ),
            (
                "onboarding.template_bound",
                {
                    "template_id": run.template_id,
                    "template_title": run.template_title,
                    "completed_steps": run.completed_steps,
                },
            ),
            (
                "onboarding.progress_synced",
                {
                    "status": run.status,
                    "stage": run.stage,
                    "next_stage": run.next_stage,
                    "progress_pct": run.progress_pct,
                    "version": run.version,
                    "audit_checksum": run.audit_checksum,
                },
            ),
        ]
        for stage, details in stages:
            env = CloudEventEnvelope(
                source=CANONICAL_ROUTE,
                type=EVENT_TYPE,
                subject=run.id,
                data={"stage": stage, "tenant_id": tenant_id, **details},
            )
            yield env.to_sse_frame()


_DEFAULT_SERVICE: Optional[OnboardingImporterService] = None


def get_onboarding_service() -> OnboardingImporterService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = OnboardingImporterService()
    return _DEFAULT_SERVICE


def reset_onboarding_service() -> None:
    global _DEFAULT_SERVICE
    _DEFAULT_SERVICE = None
