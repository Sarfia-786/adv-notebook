"""Pydantic v2 contract schemas for R41-F30 (R34 Neural OCR & R43 Attachment Ingestion)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F30"
CONTRACT_VERSION = "contracts.pdf.ops.http.v1"
TABLE_NAME = "adv_notebook_ocr_extraction_jobs_f30"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r34-neural-ocr-r43-attachment-ingestion"
ALIAS_ROUTE = "/api/v2/adv_notebook/ocr-ingest"
EVENT_TYPE = "com.strataiq.r41.r34_neural_ocr_r43_attachment_ingestion.v1"

OcrMimeType = Literal[
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/tiff",
]
OcrEngine = Literal["tesseract", "surya", "paddleocr", "minicpm_v"]
OcrJobStatus = Literal["extracted", "needs_review", "archived"]


class WordBoxInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=256)
    page: int = Field(ge=1, le=5000)
    bbox: list[float] = Field(min_length=4, max_length=4)
    confidence: float = Field(ge=0.0, le=1.0)


class OcrJobCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attachment_name: str = Field(min_length=1, max_length=160)
    mime_type: OcrMimeType = "application/pdf"
    page_count: int = Field(default=1, ge=1, le=2000)
    attachment_url: Optional[str] = None
    words: list[WordBoxInput] = Field(min_length=1, max_length=500)
    table_headers: list[str] = Field(default_factory=list, max_length=32)


class OcrJobUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    force_engine: Optional[OcrEngine] = None
    status_override: Optional[OcrJobStatus] = None


class OcrJobRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    attachment_name: str
    mime_type: str
    page_count: int
    attachment_url: Optional[str] = None
    selected_engine: str
    mean_confidence: float
    word_count: int
    markdown_table: str
    ocr_digest_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class OcrJobListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[OcrJobRunResponse]
    total: int
    degraded: bool = False
