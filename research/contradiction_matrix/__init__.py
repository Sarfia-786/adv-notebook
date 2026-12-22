"""R41-F47: Automated Contradiction, Consensus & Bias Matrix."""

from research.contradiction_matrix.automated_contradiction_consensus_bias_matrix_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
)
from research.contradiction_matrix.automated_contradiction_consensus_bias_matrix_service import (
    ContradictionMatrixService,
    get_contradiction_matrix_service,
    reset_contradiction_matrix_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "ContradictionMatrixService",
    "EVENT_TYPE",
    "FEATURE_ID",
    "TABLE_NAME",
    "get_contradiction_matrix_service",
    "reset_contradiction_matrix_service",
]
