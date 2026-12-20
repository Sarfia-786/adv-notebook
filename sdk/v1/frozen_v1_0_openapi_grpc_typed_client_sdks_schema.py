"""Pydantic v2 contract schemas for R41-F16 (Frozen v1.0 OpenAPI/gRPC & Typed Client SDKs)."""

from __future__ import annotations

import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

FEATURE_ID = "R41-F16"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_api_key_grants_f16"
CANONICAL_ROUTE = "/api/v2/adv_notebook/frozen-v1-0-openapi-grpc-typed-client-sdks"
ALIAS_ROUTE = "/api/v2/adv_notebook/sdk-v1"
EVENT_TYPE = "com.strataiq.r41.frozen_v1_0_openapi_grpc_typed_client_sdks.v1"

SdkTarget = Literal["python", "typescript", "go", "rust"]
GrantStatus = Literal["active", "rotated", "revoked"]

_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
_SCOPE_RE = re.compile(r"^[a-z0-9_]+:[a-z0-9_*]+$")


class SdkV1GrantCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grant_name: str = Field(min_length=1, max_length=120)
    contract_semver: str = Field(default="1.0.0", min_length=5, max_length=32)
    sdk_targets: list[SdkTarget] = Field(min_length=1, max_length=4)
    scopes: list[str] = Field(min_length=1, max_length=32)
    expires_in_days: int = Field(default=90, ge=1, le=365)
    openapi_spec_summary: dict[str, Any] = Field(default_factory=dict)

    @field_validator("contract_semver")
    @classmethod
    def validate_semver(cls, value: str) -> str:
        clean = value.strip()
        if not _SEMVER_RE.match(clean):
            raise ValueError("contract_semver must be valid SemVer (e.g. 1.0.0).")
        if not clean.startswith("1."):
            raise ValueError(
                "Frozen v1.0 contract_semver must stay in major version 1.x."
            )
        return clean

    @field_validator("scopes")
    @classmethod
    def validate_scopes(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for scope in values:
            item = scope.strip().lower()
            if not _SCOPE_RE.match(item):
                raise ValueError(
                    f"Invalid scope format '{scope}'; expected 'domain:action'."
                )
            if item not in cleaned:
                cleaned.append(item)
        return cleaned


class SdkV1GrantUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    rotate_key: bool = False
    add_scopes: list[str] = Field(default_factory=list)
    revoke_scopes: list[str] = Field(default_factory=list)
    status_override: Optional[GrantStatus] = None


class SdkV1GrantVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw_token: str = Field(min_length=1, max_length=512)


class SdkV1GrantVerifyResponse(BaseModel):
    valid: bool
    grant_id: Optional[str] = None
    scopes: list[str] = Field(default_factory=list)


class SdkV1GrantRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    grant_name: str
    contract_semver: str
    sdk_targets: list[str]
    scopes: list[str]
    key_prefix: str
    key_sha256: str
    schema_freeze_sha256: str
    rotation_count: int
    expires_in_days: int
    issued_token_once: Optional[str] = None
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class SdkV1GrantListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[SdkV1GrantRunResponse]
    total: int
    degraded: bool = False
