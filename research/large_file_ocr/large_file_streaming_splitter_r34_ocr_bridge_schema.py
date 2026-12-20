"""Pydantic v2 schemas for R41-F42 (Large-File Streaming Splitter & R34 OCR Bridge)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F42"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_large_file_splitter_f42"
CANONICAL_ROUTE = "/api/v2/adv_notebook/large-file-streaming-splitter-r34-ocr-bridge"
ALIAS_ROUTE = "/api/v2/adv_notebook/large-file-splitter"
EVENT_TYPE = "com.strataiq.r41.large_file_streaming_splitter_r34_ocr_bridge.v1"

SplitterStatus = Literal["queued_ocr", "ocr_completed", "purged"]


class LargeFileSplitterCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=2, max_length=240)
    file_size_mb: float = Field(gt=0.0, le=100000.0)
    total_pages: int = Field(ge=1, le=200000)
    chunk_pages: int = Field(default=60, ge=5, le=500)
    auto_purge_temp: bool = True
    remote_source_url: Optional[str] = Field(default=None, max_length=512)


class LargeFileSplitterUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    completed_chunks: Optional[int] = Field(default=None, ge=0, le=50000)
    status_override: Optional[SplitterStatus] = None


class LargeFileSplitterRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    filename: str
    file_size_mb: float
    total_pages: int
    chunk_pages: int
    total_chunks: int
    completed_chunks: int
    auto_purge_temp: bool
    large_file_sla_met: bool
    chunk_manifest_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class LargeFileSplitterListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[LargeFileSplitterRunResponse]
    total: int
    degraded: bool = False


class FileSplitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_name: str = Field(min_length=1, max_length=240)
    total_bytes: int = Field(ge=1)
    total_pages: int = Field(ge=1)
    pages_per_batch: int = Field(default=10, ge=1, le=500)
    purge_temp_chunks: bool = True


class FileSplitResponse(BaseModel):
    run_id: str
    tenant_id: str
    file_name: str
    batch_count: int
    batches: list[dict[str, Any]]
    temp_chunks_purged: bool
    manifest_sha256: str
