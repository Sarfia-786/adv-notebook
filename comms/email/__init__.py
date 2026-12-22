"""R41-F26: R25 Branded Email Edge & Inbound Reply Pipe."""

from comms.email.r25_branded_email_edge_inbound_reply_pipe_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
)
from comms.email.r25_branded_email_edge_inbound_reply_pipe_service import (
    EmailEdgeService,
    get_email_edge_service,
    reset_email_edge_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "EmailEdgeService",
    "FEATURE_ID",
    "TABLE_NAME",
    "get_email_edge_service",
    "reset_email_edge_service",
]
