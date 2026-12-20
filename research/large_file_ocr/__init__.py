"""R41-F42: Large-File Streaming Splitter & R34 OCR Bridge."""

from research.large_file_ocr.large_file_streaming_splitter_r34_ocr_bridge_schema import (
    ALIAS_ROUTE,
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    EVENT_TYPE,
    FEATURE_ID,
    TABLE_NAME,
)
from research.large_file_ocr.large_file_streaming_splitter_r34_ocr_bridge_service import (
    LargeFileSplitterService,
    get_large_file_splitter_service,
    reset_large_file_splitter_service,
)

__all__ = [
    "ALIAS_ROUTE",
    "CANONICAL_ROUTE",
    "CONTRACT_VERSION",
    "EVENT_TYPE",
    "FEATURE_ID",
    "LargeFileSplitterService",
    "TABLE_NAME",
    "get_large_file_splitter_service",
    "reset_large_file_splitter_service",
]
