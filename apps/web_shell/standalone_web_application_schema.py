"""Pydantic v2 contract schemas for R41-F38 (Standalone Web Application)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F38"
CONTRACT_VERSION = "contracts.ui.webshell.npm.v1"
TABLE_NAME = "adv_notebook_web_workspace_sessions_f38"
CANONICAL_ROUTE = "/api/v2/adv_notebook/standalone-web-application"
ALIAS_ROUTE = "/api/v2/session/bootstrap"
EVENT_TYPE = "com.strataiq.r41.standalone_web_application.v1"

WebRoute = Literal["/notebooks", "/discover", "/settings", "/prod-studio"]
ThemeToken = Literal["dtcg-light", "dtcg-dark", "dtcg-high-contrast"]
WebSessionStatus = Literal["active", "degraded", "signed_out"]


class WebSessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=120)
    active_route: WebRoute = "/notebooks"
    theme_token: ThemeToken = "dtcg-dark"
    lcp_ms: float = Field(default=680.0, gt=0.0, le=10000.0)
    cls_score: float = Field(default=0.02, ge=0.0, le=1.0)
    inp_ms: float = Field(default=48.0, gt=0.0, le=2000.0)
    standalone_mode: bool = True
    prefs: dict[str, str] = Field(default_factory=dict)


class WebSessionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    active_route: Optional[WebRoute] = None
    theme_token: Optional[ThemeToken] = None
    prefs: Optional[dict[str, str]] = None
    status_override: Optional[WebSessionStatus] = None


class WebSessionRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    user_id: str
    active_route: str
    theme_token: str
    lcp_ms: float
    cls_score: float
    inp_ms: float
    cwv_sla_met: bool
    standalone_mode: bool
    prefs: dict[str, str] = Field(default_factory=dict)
    session_digest_sha256: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class WebSessionListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[WebSessionRunResponse]
    total: int
    degraded: bool = False


class BundleAssetEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    content: str
    expected_sri_sha384: Optional[str] = None


class WebManifestVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assets: list[BundleAssetEntry] = Field(min_length=1)
    connect_src: list[str] = Field(default_factory=lambda: ["'self'"])
    script_nonce: str = Field(min_length=8)


class WebManifestVerifyResponse(BaseModel):
    run_id: str
    tenant_id: str
    verified: bool
    csp_header: str
    asset_sri_map: dict[str, str]
    mismatched_assets: list[str]
    manifest_sha256: str
