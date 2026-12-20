"""Pydantic v2 schemas for R41-F69: R08 End-to-End Encrypted Private Research Vaults."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F69"
TABLE_NAME = "adv_notebook_e2ee_research_vaults_f69"
CANONICAL_ROUTE = (
    "/api/v2/adv_notebook/r08-end-to-end-encrypted-private-research-vaults"
)
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f69"
SCHEMA_VERSION = "1.0.0"


class E2eeVaultCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vault_name: str = Field(min_length=1, max_length=200)
    ciphertext_b64: str = Field(min_length=16, max_length=200000)
    nonce_b64: str = Field(min_length=12, max_length=64)
    key_id: str = Field(min_length=1, max_length=128)
    blind_index_terms: list[str] = Field(default_factory=list)
    server_rag_disabled: bool = Field(default=True)


class E2eeVaultUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    status_override: Optional[str] = Field(default=None, min_length=1, max_length=64)
    key_id: Optional[str] = Field(default=None, min_length=1, max_length=128)


class E2eeSealRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plaintext_utf8: str = Field(min_length=1, max_length=100000)
    client_key_b64: str = Field(min_length=32, max_length=128)
    aad: str = Field(default="", max_length=512)
    index_terms: list[str] = Field(default_factory=list)


class E2eeSealResponse(BaseModel):
    run_id: str
    tenant_id: str
    algorithm: str
    nonce_b64: str
    ciphertext_b64: str
    blind_index_hashes: list[str]
    zero_server_plaintext: bool
    envelope_sha256: str


class E2eeVaultRunResponse(BaseModel):
    schema_version: str = SCHEMA_VERSION
    feature_id: str = FEATURE_ID
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    vault_name: str
    key_id: str
    ciphertext_sha256: str
    blind_index_count: int
    server_rag_disabled: bool
    audit_checksum: str
    created_at: str
    updated_at: str
    replayed: bool = False
    degraded: bool = False
    latency_ms: float = 0.0


class E2eeVaultListResponse(BaseModel):
    items: list[E2eeVaultRunResponse]
    total: int
    limit: int
    offset: int
