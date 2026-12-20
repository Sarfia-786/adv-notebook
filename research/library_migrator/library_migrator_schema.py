"""Pydantic v2 schemas for R41-F78: Zotero, Readwise, Obsidian & NotebookLM One-Click Migrator."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F78"
TABLE_NAME = "adv_notebook_library_migrator_f78"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/zotero-readwise-obsidian-notebooklm-one-click-migrator"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f78"
SCHEMA_VERSION = "1.0.0"


class LibraryImportItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=300)
    tags: list[str] = Field(default_factory=list)
    corrupt: bool = False


class LibraryMigratorCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    source_platform: str = Field(
        default="zotero", pattern="^(zotero|readwise|obsidian|notebooklm)$"
    )
    items: list[LibraryImportItem] = Field(default_factory=list)


class LibraryMigratorUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)


class LibraryMigrateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_platform: str = Field(pattern="^(zotero|readwise|obsidian|notebooklm)$")
    items: list[LibraryImportItem] = Field(min_length=1)


class LibraryMigrateResponse(BaseModel):
    run_id: str
    tenant_id: str
    source_platform: str
    imported_count: int
    skipped_corrupt_ids: list[str]
    preserved_tags: list[str]
    migration_sha256: str


class LibraryMigratorRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    title: str
    source_platform: str
    imported_count: int
    skipped_corrupt_ids: list[str]
    preserved_tags: list[str]
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class LibraryMigratorListResponse(BaseModel):
    items: list[LibraryMigratorRunResponse]
    total: int
    limit: int
    offset: int
