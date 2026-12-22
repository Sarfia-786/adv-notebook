"""Pydantic v2 contract schemas for R41-F40 (Final Platform Integration — P6: StrataIQ Intelligence Cloud)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F40"
CONTRACT_VERSION = "contracts.platform.sdk.p1_p8.v1"
TABLE_NAME = "adv_notebook_platform_integration_bindings_f40"
CANONICAL_ROUTE = "/api/v2/adv_notebook/final-platform-integration"
ALIAS_ROUTE = "/api/v2/adv_notebook/platform-p6"
EVENT_TYPE = "com.strataiq.r41.final_platform_integration_p6_strataiq_intellige.v1"

PlatformId = Literal["P6-StrataIQ", "P2-Signet", "P7-VitaTalent"]
PlatformBindingStatus = Literal["bound", "standalone_fallback", "detached"]


class PlatformBindingCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform_id: PlatformId = "P6-StrataIQ"
    participating_repos: list[str] = Field(min_length=1, max_length=16)
    zed_token: str = Field(min_length=4, max_length=128)
    standalone_fallback_enabled: bool = True
    hop_overhead_ms: float = Field(default=14.0, gt=0.0, le=2000.0)
    fallback_budget_ms: float = Field(default=250.0, gt=0.0, le=5000.0)


class PlatformBindingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    participating_repos: Optional[list[str]] = Field(
        default=None, min_length=1, max_length=16
    )
    standalone_fallback_enabled: Optional[bool] = None
    status_override: Optional[PlatformBindingStatus] = None


class PlatformBindingRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    platform_id: str
    participating_repos: list[str]
    zed_token_sha256: str
    standalone_fallback_enabled: bool
    hop_overhead_ms: float
    fallback_budget_ms: float
    hop_sla_met: bool
    fallback_sla_met: bool
    binding_attestation_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class PlatformBindingListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[PlatformBindingRunResponse]
    total: int
    degraded: bool = False
