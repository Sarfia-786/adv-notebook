"""Versioned Pydantic v2 schemas for R41-F13 (R03 CloudEvents & Durable Workflow Bridge)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F13"
ENTITY_TABLE = "adv_notebook_cloudevents_outbox_f13"
EVENT_TYPE = "com.strataiq.r41.r03_cloudevents_durable_workflow_bridge.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r03-cloudevents-durable-workflow-bridge"
ALIAS_ROUTE = "/api/v2/adv_notebook/workflow-bridge"
CONTRACT_VERSION = "contracts.workflow.cloudevents.v1"


class WorkflowEventInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_type: str = Field(..., min_length=1, max_length=128)
    source: str = Field(..., min_length=1, max_length=256)
    payload: dict[str, Any] = Field(default_factory=dict)
    max_retries: int = Field(default=3, ge=0, le=10)


class WorkflowBridgeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["contracts.workflow.cloudevents.v1", "internal.core.v1"] = (
        "contracts.workflow.cloudevents.v1"
    )
    workflow_id: str = Field(..., min_length=1, max_length=128)
    target_webhook_url: Optional[str] = None
    events: list[WorkflowEventInput] = Field(..., min_length=1, max_length=64)
    metadata: dict[str, Any] = Field(default_factory=dict)


class WorkflowBridgeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    status_override: Optional[Literal["enqueued", "dispatched", "dead_letter"]] = None
    acknowledge_event_ids: list[str] = Field(default_factory=list, max_length=64)


class WorkflowBridgeRunResponse(BaseModel):
    schema_version: str = "contracts.workflow.cloudevents.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    workflow_id: str
    outbox_event_count: int
    acknowledged_count: int
    outbox_digest: str
    target_webhook_url: Optional[str] = None
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class WorkflowBridgeListResponse(BaseModel):
    schema_version: str = "contracts.workflow.cloudevents.v1"
    tenant_id: str
    items: list[WorkflowBridgeRunResponse]
    total: int
