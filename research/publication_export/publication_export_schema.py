"""Pydantic v2 schemas for R41-F61: Publication-Grade R01 PDF, LaTeX & BibTeX/RIS Export."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F61"
TABLE_NAME = "adv_notebook_publication_export_f61"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/publication-grade-r01-pdf-latex-bibtex-ris-export"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f61"
SCHEMA_VERSION = "1.0.0"


class CitationEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cite_key: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=300)
    authors: list[str] = Field(min_length=1)
    year: int = Field(ge=1000, le=2100)
    venue: str = Field(default="", max_length=200)
    doi: Optional[str] = Field(default=None, max_length=128)
    isbn: Optional[str] = Field(default=None, max_length=32)


class PublicationExportCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    body_markdown: str = Field(min_length=1, max_length=200000)
    export_format: str = Field(default="bibtex", pattern="^(bibtex|ris|latex|pdf)$")
    citations: list[CitationEntry] = Field(default_factory=list)


class PublicationExportUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)


class PublicationExportActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    body_markdown: str = Field(min_length=1, max_length=200000)
    citations: list[CitationEntry] = Field(min_length=1)


class PublicationExportActionResponse(BaseModel):
    run_id: str
    tenant_id: str
    bibtex_content: str
    ris_content: str
    latex_content: str
    valid_doi_count: int
    invalid_doi_keys: list[str]
    export_sha256: str


class PublicationExportRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    title: str
    export_format: str
    citation_count: int
    valid_doi_count: int
    invalid_doi_keys: list[str]
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class PublicationExportListResponse(BaseModel):
    items: list[PublicationExportRunResponse]
    total: int
    limit: int
    offset: int
