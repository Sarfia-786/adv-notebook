"""R41-F44: Cross-Notebook Federated Synthesis & Meta-Workspaces."""

from research.meta_workspace.cross_notebook_federated_synthesis_meta_workspaces_adapter import (
    LATENCY_SLA_THRESHOLD_MS,
    MetaWorkspaceRepository,
    compute_federation_graph_digest,
    deduplicate_notebook_ids,
    resolve_effective_acl_scopes,
)
from research.meta_workspace.cross_notebook_federated_synthesis_meta_workspaces_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
    MetaWorkspaceCreateRequest,
    MetaWorkspaceListResponse,
    MetaWorkspaceRunResponse,
    MetaWorkspaceStatus,
    MetaWorkspaceUpdateRequest,
)
from research.meta_workspace.cross_notebook_federated_synthesis_meta_workspaces_service import (
    MetaWorkspaceService,
    get_meta_workspace_service,
    reset_meta_workspace_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "LATENCY_SLA_THRESHOLD_MS",
    "TABLE_NAME",
    "MetaWorkspaceCreateRequest",
    "MetaWorkspaceListResponse",
    "MetaWorkspaceRepository",
    "MetaWorkspaceRunResponse",
    "MetaWorkspaceService",
    "MetaWorkspaceStatus",
    "MetaWorkspaceUpdateRequest",
    "compute_federation_graph_digest",
    "deduplicate_notebook_ids",
    "get_meta_workspace_service",
    "reset_meta_workspace_service",
    "resolve_effective_acl_scopes",
]
