"""Pydantic v2 contract schemas for R41-F27 (SSO SAML/OIDC, SCIM & Immutable Audit Log)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F27"
CONTRACT_VERSION = "contracts.auth.rebac.grpc.v1"
TABLE_NAME = "adv_notebook_enterprise_scim_sync_f27"
CANONICAL_ROUTE = "/api/v2/adv_notebook/sso-saml-oidc-scim-immutable-audit-log"
ALIAS_ROUTE = "/api/v2/adv_notebook/enterprise-sso"
EVENT_TYPE = "com.strataiq.r41.sso_saml_oidc_scim_immutable_audit_log.v1"

IdpProtocol = Literal["saml2", "oidc"]
ScimSyncStatus = Literal["synced", "paused", "revoked"]


class EnterpriseSsoCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idp_protocol: IdpProtocol = "oidc"
    issuer_url: str = Field(min_length=8, max_length=512)
    scim_group_id: str = Field(min_length=1, max_length=120)
    member_ids: list[str] = Field(min_length=1, max_length=256)
    target_resource: str = Field(min_length=3, max_length=160)
    rebac_relation: Literal["viewer", "editor", "admin"] = "editor"


class EnterpriseSsoUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    add_members: list[str] = Field(default_factory=list)
    remove_members: list[str] = Field(default_factory=list)
    rebac_relation: Optional[Literal["viewer", "editor", "admin"]] = None
    status_override: Optional[ScimSyncStatus] = None


class EnterpriseSsoAuditVerifyResponse(BaseModel):
    valid: bool
    audit_chain_sha256: str
    version: int


class EnterpriseSsoRunResponse(BaseModel):
    schema_version: str = "contracts.auth.rebac.grpc.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    idp_protocol: str
    issuer_url: str
    scim_group_id: str
    target_resource: str
    rebac_relation: str
    member_count: int
    rebac_tuples: list[str]
    audit_chain_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class EnterpriseSsoListResponse(BaseModel):
    schema_version: str = "contracts.auth.rebac.grpc.v1"
    items: list[EnterpriseSsoRunResponse]
    total: int
    degraded: bool = False
