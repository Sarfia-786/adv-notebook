"""Versioned Pydantic v2 schemas for R41-F09 (R22 Authzed ReBAC & Tenant Isolation)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F09"
ENTITY_TABLE = "adv_notebook_reliability_incidents_f09"
EVENT_TYPE = "com.strataiq.r41.r22_authzed_rebac_tenant_isolation.v1"
CANONICAL_ROUTE = "/api/v2/adv_notebook/r22-authzed-rebac-tenant-isolation"
ALIAS_ROUTE = "/api/v2/adv_notebook/rebac"
CONTRACT_VERSION = "contracts.auth.rebac.grpc.v1"


class RebacTupleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_type: str = Field(..., min_length=1, max_length=64)
    resource_id: str = Field(..., min_length=1, max_length=128)
    relation: Literal["owner", "editor", "viewer", "member"]
    subject_id: str = Field(..., min_length=1, max_length=128)


class RebacCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["contracts.auth.rebac.grpc.v1", "internal.core.v1"] = (
        "contracts.auth.rebac.grpc.v1"
    )
    resource_type: str = Field(..., min_length=1, max_length=64)
    resource_id: str = Field(..., min_length=1, max_length=128)
    permission: Literal["read", "write", "admin", "share"]
    subject_id: str = Field(..., min_length=1, max_length=128)
    tuples: list[RebacTupleInput] = Field(..., min_length=1, max_length=128)
    zed_token: Optional[str] = Field(default=None, max_length=128)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RebacUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    tuples: list[RebacTupleInput] = Field(..., min_length=1, max_length=128)
    status_override: Optional[Literal["allowed", "denied", "revoked"]] = None


class RebacRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    resource_ref: str
    permission: str
    subject_id: str
    allowed: bool
    matched_relation: Optional[str] = None
    zed_token: str
    outbox_event_id: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class RebacListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    tenant_id: str
    items: list[RebacRunResponse]
    total: int


class RebacEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_id: str = Field(..., min_length=1, max_length=128)
    relation: str = Field(..., min_length=1, max_length=64)
    resource_type: str = Field(..., min_length=1, max_length=64)
    resource_id: str = Field(..., min_length=1, max_length=128)
    tuples: list[dict[str, str]] = Field(default_factory=list)


class RebacEvaluateResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    run_id: str
    tenant_id: str
    allowed: bool
    zed_token: str
    matched_path: list[str]
    evaluated_tuples: int
