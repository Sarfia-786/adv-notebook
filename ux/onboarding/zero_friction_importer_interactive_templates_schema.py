"""Versioned Pydantic v2 schemas for R41-F19 (Zero-Friction Importer & Interactive Templates)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F19"
CONTRACT_VERSION = "internal.core.v1"
TABLE_NAME = "adv_notebook_onboarding_progress_f19"
ENTITY_TABLE = TABLE_NAME
CANONICAL_ROUTE = "/api/v2/adv_notebook/zero-friction-importer-interactive-templates"
ALIAS_ROUTE = "/api/v2/adv_notebook/onboarding-importer"
EVENT_TYPE = "com.strataiq.r41.zero_friction_importer_interactive_templates.v1"


class OnboardingCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["internal.core.v1"] = "internal.core.v1"
    workspace_name: str = Field(..., min_length=1, max_length=120)
    template_id: Literal[
        "academic_lit_review",
        "legal_vdr_diligence",
        "market_strategy_brief",
        "technical_architecture_rfc",
        "podcast_research_pack",
    ] = "academic_lit_review"
    import_source_type: Literal[
        "markdown",
        "pdf_bundle",
        "notion_export",
        "zotero_bib",
        "url_feed",
    ] = "markdown"
    import_source_url: Optional[str] = None
    item_count: int = Field(default=1, ge=1, le=50000)
    completed_steps: list[str] = Field(default_factory=lambda: ["welcome"])
    metadata: dict[str, Any] = Field(default_factory=dict)


class OnboardingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    advance_to_stage: Optional[
        Literal["welcome", "source_imported", "template_applied", "completed"]
    ] = None
    add_completed_steps: list[str] = Field(default_factory=list)
    apply_template_id: Optional[
        Literal[
            "academic_lit_review",
            "legal_vdr_diligence",
            "market_strategy_brief",
            "technical_architecture_rfc",
            "podcast_research_pack",
        ]
    ] = None


class OnboardingRunResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    workspace_name: str
    stage: str
    next_stage: Optional[str] = None
    progress_pct: float
    template_id: str
    template_title: str
    template_sections: list[str]
    import_source_type: str
    import_source_url: Optional[str] = None
    item_count: int
    completed_steps: list[str]
    manifest_checksum: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class OnboardingListResponse(BaseModel):
    schema_version: str = "internal.core.v1"
    tenant_id: str
    items: list[OnboardingRunResponse]
    total: int
