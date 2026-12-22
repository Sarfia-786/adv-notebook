"""Pydantic v2 schemas for R41-F74: Scheduled Autonomous Research Briefings via R03."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F74"
TABLE_NAME = "adv_notebook_scheduled_briefings_f74"
CANONICAL_ROUTE = "/api/v2/adv_notebook/scheduled-autonomous-research-briefings-via-r03"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f74"
SCHEMA_VERSION = "1.0.0"


class ScheduledBriefingCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    cron_expr: str = Field(min_length=1, max_length=120)
    previous_source_hashes: list[str] = Field(default_factory=list)
    current_source_hashes: list[str] = Field(default_factory=list)
    estimated_cost_usd: float = Field(default=0.05, ge=0.0)
    max_budget_usd: float = Field(default=1.0, gt=0.0)


class ScheduledBriefingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)
    cron_expr: Optional[str] = Field(default=None, min_length=1, max_length=120)


class BriefingDispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cron_expr: str
    previous_source_hashes: list[str] = Field(default_factory=list)
    current_source_hashes: list[str] = Field(default_factory=list)
    estimated_cost_usd: float = Field(default=0.05, ge=0.0)
    max_budget_usd: float = Field(default=1.0, gt=0.0)


class BriefingDispatchResponse(BaseModel):
    run_id: str
    tenant_id: str
    cron_expr: str
    changed_sources_count: int
    budget_approved: bool
    should_dispatch: bool
    skip_reason: Optional[str] = None
    dispatch_sha256: str


class ScheduledBriefingRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    title: str
    cron_expr: str
    changed_sources_count: int
    budget_approved: bool
    should_dispatch: bool
    skip_reason: Optional[str] = None
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class ScheduledBriefingListResponse(BaseModel):
    items: list[ScheduledBriefingRunResponse]
    total: int
    limit: int
    offset: int
