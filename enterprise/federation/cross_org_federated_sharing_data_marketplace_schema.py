"""Pydantic v2 contract schemas for R41-F37 (Cross-Org Federated Sharing & Data Marketplace)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F37"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_ecosystem_federation_links_f37"
CANONICAL_ROUTE = "/api/v2/adv_notebook/cross-org-federated-sharing-data-marketplace"
ALIAS_ROUTE = "/api/v2/adv_notebook/federation"
EVENT_TYPE = "com.strataiq.r41.cross_org_federated_sharing_data_marketplace.v1"

FederationStatus = Literal["active", "suspended", "revoked"]


class FederationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    partner_org_id: str = Field(min_length=2, max_length=120)
    partner_endpoint_url: str = Field(min_length=8, max_length=512)
    shared_capabilities: list[str] = Field(min_length=1, max_length=16)
    negotiation_ms: float = Field(default=19.5, gt=0.0, le=5000.0)


class FederationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    shared_capabilities: Optional[list[str]] = Field(
        default=None, min_length=1, max_length=16
    )
    status_override: Optional[FederationStatus] = None


class FederationRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    partner_org_id: str
    partner_endpoint_url: str
    negotiated_capabilities: list[str]
    negotiation_ms: float
    negotiation_sla_met: bool
    handshake_hmac_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class FederationListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[FederationRunResponse]
    total: int
    degraded: bool = False
