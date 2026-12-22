"""Pydantic v2 contract schemas for R41-F33 (Full i18n, RTL & Regional Compliance Pack)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F33"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_i18n_override_bundles_f33"
CANONICAL_ROUTE = "/api/v2/adv_notebook/full-i18n-rtl-regional-compliance-pack"
ALIAS_ROUTE = "/api/v2/adv_notebook/i18n-pack"
EVENT_TYPE = "com.strataiq.r41.full_i18n_rtl_regional_compliance_pack.v1"

ComplianceRegime = Literal["gdpr", "ccpa", "dpdp", "pipl", "global"]
BundleStatus = Literal["compiled", "published", "archived"]
TextDirection = Literal["rtl", "ltr"]


class I18nBundleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    locale: str = Field(min_length=2, max_length=16)
    compliance_regime: ComplianceRegime = "global"
    messages: dict[str, str] = Field(min_length=1)
    fallback_locale: str = Field(default="en-US", min_length=2, max_length=16)


class I18nBundleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    override_messages: dict[str, str] = Field(default_factory=dict)
    compliance_regime: Optional[ComplianceRegime] = None
    status_override: Optional[BundleStatus] = None


class I18nBundleRunResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    locale: str
    fallback_locale: str
    compliance_regime: str
    text_direction: TextDirection
    message_count: int
    icu_placeholder_count: int
    gzip_bytes: int
    size_sla_met: bool
    bundle_sha256: str
    compliance_warnings: list[str] = Field(default_factory=list)
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0
    created_at: str
    updated_at: str


class I18nBundleListResponse(BaseModel):
    schema_version: str = CONTRACT_VERSION
    items: list[I18nBundleRunResponse]
    total: int
    degraded: bool = False
