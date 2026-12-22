"""R41-F59: Structured Extraction Tables (Lit Review / Due Diligence)."""

from research.extraction_tables.extraction_tables_adapter import (
    ExtractionTableRepository,
    extract_cited_matrix,
)
from research.extraction_tables.extraction_tables_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
    ExtractionCell,
    ExtractionColumnSpec,
    ExtractionDocumentInput,
    ExtractionGridRequest,
    ExtractionGridResponse,
    ExtractionRow,
    ExtractionTableCreateRequest,
    ExtractionTableListResponse,
    ExtractionTableRunResponse,
    ExtractionTableUpdateRequest,
)
from research.extraction_tables.extraction_tables_service import (
    ExtractionTablesService,
    get_extraction_tables_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "TABLE_NAME",
    "ExtractionCell",
    "ExtractionColumnSpec",
    "ExtractionDocumentInput",
    "ExtractionGridRequest",
    "ExtractionGridResponse",
    "ExtractionRow",
    "ExtractionTableCreateRequest",
    "ExtractionTableListResponse",
    "ExtractionTableRepository",
    "ExtractionTableRunResponse",
    "ExtractionTablesService",
    "ExtractionTableUpdateRequest",
    "extract_cited_matrix",
    "get_extraction_tables_service",
]
