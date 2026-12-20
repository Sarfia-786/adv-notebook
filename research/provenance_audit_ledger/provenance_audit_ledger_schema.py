"""Pydantic v2 schemas for R41-F72: Immutable Research Provenance & Audit Ledger (R07)."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F72"
TABLE_NAME = "adv_notebook_provenance_audit_ledger_f72"
CANONICAL_ROUTE = "/api/v2/adv_notebook/immutable-research-provenance-audit-ledger"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f72"
SCHEMA_VERSION = "1.0.0"


class ProvenanceLedgerEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entry_id: str = Field(min_length=1, max_length=100)
    prev_hash: str = Field(min_length=1, max_length=128)
    source_hashes: list[str] = Field(min_length=1)
    model_id: str = Field(min_length=1, max_length=120)
    prompt_sha256: str = Field(min_length=8, max_length=128)
    output_sha256: str = Field(min_length=8, max_length=128)
    claimed_entry_hash: Optional[str] = Field(default=None, max_length=128)


class ProvenanceLedgerCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brief_id: str = Field(min_length=1, max_length=120)
    compliance_profile: str = Field(
        default="SOC2_FDA_21CFR11",
        pattern="^(SOC2_FDA_21CFR11|HIPAA_WORM|FINRA_4511)$",
    )
    entries: list[ProvenanceLedgerEntry] = Field(min_length=1)


class ProvenanceLedgerUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)


class ProvenanceVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entries: list[ProvenanceLedgerEntry] = Field(min_length=1)


class ProvenanceVerifyResponse(BaseModel):
    run_id: str
    tenant_id: str
    chain_valid: bool
    verified_count: int
    tampered_entry_ids: list[str]
    head_hash: str
    receipt_sha256: str


class ProvenanceLedgerRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    brief_id: str
    compliance_profile: str
    entry_count: int
    chain_valid: bool
    head_hash: str
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class ProvenanceLedgerListResponse(BaseModel):
    items: list[ProvenanceLedgerRunResponse]
    total: int
    limit: int
    offset: int
