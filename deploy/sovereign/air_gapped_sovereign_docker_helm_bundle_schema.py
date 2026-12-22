"""Pydantic v2 contract schemas for R41-F31 (Air-Gapped Sovereign Docker/Helm Bundle)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F31"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_deployment_release_meta_f31"
CANONICAL_ROUTE = "/api/v2/adv_notebook/air-gapped-sovereign-docker-helm-bundle"
ALIAS_ROUTE = "/api/v2/adv_notebook/sovereign-deploy"
EVENT_TYPE = "com.strataiq.r41.air_gapped_sovereign_docker_helm_bundle.v1"

ReleaseStatus = Literal["staged", "reconciled", "rolled_back"]


class SovereignDeployCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    release_version: str = Field(min_length=1, max_length=64)
    target_cluster: str = Field(min_length=2, max_length=120)
    air_gapped: bool = True
    boot_time_seconds: float = Field(default=54.0, gt=0.0, le=3600.0)
    image_digests: list[str] = Field(min_length=1, max_length=64)
    mirror_registry_url: Optional[str] = Field(default=None, max_length=512)


class SovereignDeployUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    boot_time_seconds: Optional[float] = Field(default=None, gt=0.0, le=3600.0)
    status_override: Optional[ReleaseStatus] = None


class SovereignDeployRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    release_version: str
    target_cluster: str
    air_gapped: bool
    boot_time_seconds: float
    boot_sla_met: bool
    pinned_image_count: int
    gitops_manifest_sha256: str
    rendered_manifests: dict[str, str] = Field(default_factory=dict)
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class SovereignDeployListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    items: list[SovereignDeployRunResponse]
    total: int
    degraded: bool = False
