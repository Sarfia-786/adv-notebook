"""Versioned Pydantic v2 schemas for R41-F23 (R37 Embedded Analytics & Executive Dashboards)."""

from __future__ import annotations

import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

FEATURE_ID = "R41-F23"
CONTRACT_VERSION = "contracts.bi.embed.jwt.v1"
TABLE_NAME = "adv_notebook_report_schedules_f23"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r37-embedded-analytics-executive-dashboards"
ALIAS_ROUTE = "/api/v2/adv_notebook/bi-embed"
EVENT_TYPE = "com.strataiq.r41.r37_embedded_analytics_executive_dashboards.v1"

# Standard 5-field cron expression: minute hour day-of-month month day-of-week.
_CRON_FIELD_RE = r"(?:\*(?:/[1-9]\d*)?|[0-9]+(?:-[0-9]+)?(?:/[1-9]\d*)?(?:,[0-9]+(?:-[0-9]+)?(?:/[1-9]\d*)?)*)"
_CRON_5_FIELD_RE = re.compile(
    rf"^{_CRON_FIELD_RE}\s+{_CRON_FIELD_RE}\s+{_CRON_FIELD_RE}\s+{_CRON_FIELD_RE}\s+{_CRON_FIELD_RE}$"
)


def _validate_cron_expression(value: str) -> str:
    clean = value.strip()
    if not _CRON_5_FIELD_RE.match(clean):
        raise ValueError(
            "schedule_cron must be a valid 5-field cron expression (e.g. '0 8 * * 1')."
        )
    return clean


class BiScheduleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["contracts.bi.embed.jwt.v1", "internal.core.v1"] = (
        "contracts.bi.embed.jwt.v1"
    )
    dashboard_id: str = Field(..., min_length=1, max_length=120)
    dashboard_title: str = Field(..., min_length=1, max_length=160)
    schedule_cron: str = Field(default="0 8 * * 1", min_length=5, max_length=64)
    embed_ttl_seconds: int = Field(default=300, ge=60, le=900)
    widget_ids: list[str] = Field(..., min_length=1, max_length=32)
    viewer_scopes: list[str] = Field(default_factory=lambda: ["bi:read"])
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("schedule_cron")
    @classmethod
    def validate_schedule_cron(cls, value: str) -> str:
        return _validate_cron_expression(value)


class BiScheduleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    schedule_cron: Optional[str] = Field(default=None, min_length=5, max_length=64)
    rotate_embed_token: bool = False
    embed_ttl_seconds: Optional[int] = Field(default=None, ge=60, le=900)
    status_override: Optional[Literal["active", "paused", "revoked"]] = None

    @field_validator("schedule_cron")
    @classmethod
    def validate_schedule_cron(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _validate_cron_expression(value)


class BiEmbedVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=1, max_length=4096)


class BiEmbedVerifyResponse(BaseModel):
    valid: bool
    claims: dict[str, Any]


class BiScheduleRunResponse(BaseModel):
    schema_version: str = "contracts.bi.embed.jwt.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    dashboard_id: str
    dashboard_title: str
    schedule_cron: str
    widget_ids: list[str]
    viewer_scopes: list[str]
    embed_ttl_seconds: int
    embed_token_jti: str
    embed_token_sha256: str
    embed_token: Optional[str] = None
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class BiScheduleListResponse(BaseModel):
    schema_version: str = "contracts.bi.embed.jwt.v1"
    tenant_id: str
    items: list[BiScheduleRunResponse]
    total: int
