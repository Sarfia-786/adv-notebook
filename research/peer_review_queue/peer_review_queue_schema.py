"""Pydantic v2 schemas for R41-F66: Annotated Team Peer-Review & Fact-Check Sign-Off Queue."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F66"
TABLE_NAME = "adv_notebook_peer_review_queue_f66"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/annotated-team-peer-review-fact-check-sign-off-queue"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f66"
SCHEMA_VERSION = "1.0.0"


class ClaimSignOffItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1, max_length=64)
    section: str = Field(min_length=1, max_length=128)
    risk_level: str = Field(default="medium", min_length=1, max_length=32)
    verified: bool = False
    reviewer_id: Optional[str] = Field(default=None, max_length=128)


class PeerReviewCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    reviewer_id: str = Field(default="lead-reviewer", min_length=1, max_length=128)
    claims: list[ClaimSignOffItem] = Field(default_factory=list)


class PeerReviewUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)


class PeerReviewSignOffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewer_id: str = Field(min_length=1, max_length=128)
    claims: list[ClaimSignOffItem] = Field(min_length=1)


class PeerReviewSignOffResponse(BaseModel):
    run_id: str
    tenant_id: str
    reviewer_id: str
    total_claims: int
    verified_claims: int
    unverified_high_risk_ids: list[str]
    parallel_sections_cleared: list[str]
    ready_to_publish: bool
    reviewer_receipt_sha256: str


class PeerReviewRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    title: str
    reviewer_id: str
    total_claims: int
    verified_claims: int
    unverified_high_risk_ids: list[str]
    parallel_sections_cleared: list[str]
    ready_to_publish: bool
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class PeerReviewListResponse(BaseModel):
    items: list[PeerReviewRunResponse]
    total: int
    limit: int
    offset: int
