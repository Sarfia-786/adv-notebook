"""Pydantic v2 schemas for R41-F57: Source-Change Diff Alerts & Automated Brief Re-Synthesis."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F57"
TABLE_NAME = "adv_notebook_source_diff_alerts_f57"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/source-change-diff-alerts-automated-brief-resynthesis"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f57"
SCHEMA_VERSION = "1.0.0"


class SourceDiffCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1, max_length=128)
    brief_id: str = Field(min_length=1, max_length=128)
    baseline_text: str = Field(min_length=1, max_length=200000)
    updated_text: str = Field(min_length=1, max_length=200000)
    semantic_threshold: float = Field(default=0.15, ge=0.0, le=1.0)
    alert_channel: str = Field(default="r25_email_ws", min_length=1, max_length=64)


class SourceDiffUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    semantic_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class SourceDiffActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline_text: str = Field(min_length=1, max_length=200000)
    updated_text: str = Field(min_length=1, max_length=200000)
    semantic_threshold: float = Field(default=0.15, ge=0.0, le=1.0)
    brief_sections: list[str] = Field(default_factory=list)


class SourceDiffActionResponse(BaseModel):
    run_id: str
    tenant_id: str
    baseline_sha256: str
    updated_sha256: str
    semantic_change_ratio: float
    alert_triggered: bool
    resynthesis_required: bool
    added_lines: int
    removed_lines: int
    impacted_sections: list[str]
    unified_diff_preview: str
    diff_sha256: str


class SourceDiffRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    source_id: str
    brief_id: str
    baseline_sha256: str
    updated_sha256: str
    semantic_change_ratio: float
    alert_triggered: bool
    resynthesis_required: bool
    alert_channel: str
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class SourceDiffListResponse(BaseModel):
    items: list[SourceDiffRunResponse]
    total: int
    limit: int
    offset: int
