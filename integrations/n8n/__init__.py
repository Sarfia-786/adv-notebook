"""R03 CloudEvents & Durable Workflow Bridge (`R41-F13`) n8n integration package."""

from __future__ import annotations

from integrations.n8n.r03_cloudevents_durable_workflow_bridge_adapter import (
    WorkflowBridgeRepository,
    build_outbox_entries,
    validate_webhook_target,
)
from integrations.n8n.r03_cloudevents_durable_workflow_bridge_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    ENTITY_TABLE,
    EVENT_TYPE,
    FEATURE_ID,
    WorkflowBridgeCreateRequest,
    WorkflowBridgeListResponse,
    WorkflowBridgeRunResponse,
    WorkflowBridgeUpdateRequest,
    WorkflowEventInput,
)
from integrations.n8n.r03_cloudevents_durable_workflow_bridge_service import (
    WorkflowBridgeService,
    get_workflow_bridge_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "ENTITY_TABLE",
    "EVENT_TYPE",
    "FEATURE_ID",
    "WorkflowBridgeCreateRequest",
    "WorkflowBridgeListResponse",
    "WorkflowBridgeRepository",
    "WorkflowBridgeRunResponse",
    "WorkflowBridgeService",
    "WorkflowBridgeUpdateRequest",
    "WorkflowEventInput",
    "build_outbox_entries",
    "get_workflow_bridge_service",
    "validate_webhook_target",
]
