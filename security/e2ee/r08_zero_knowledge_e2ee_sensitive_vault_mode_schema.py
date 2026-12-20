"""Versioned Pydantic v2 schemas for R41-F18 (R08 Zero-Knowledge E2EE Sensitive Vault Mode)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FEATURE_ID = "R41-F18"
CONTRACT_VERSION = "contracts.auth.rebac.grpc.v1"
TABLE_NAME = "adv_notebook_security_audit_ledger_f18"
ENTITY_TABLE = TABLE_NAME
CANONICAL_ROUTE = "/api/v2/adv_notebook/r08-zero-knowledge-e2ee-sensitive-vault-mode"
ALIAS_ROUTE = "/api/v2/adv_notebook/e2ee-vault"
EVENT_TYPE = "com.strataiq.r41.r08_zero_knowledge_e2ee_sensitive_vault_mode.v1"


class E2eeVaultCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["contracts.auth.rebac.grpc.v1", "internal.core.v1"] = (
        "contracts.auth.rebac.grpc.v1"
    )
    vault_name: str = Field(..., min_length=1, max_length=120)
    classification: Literal["confidential", "restricted", "top_secret"] = "restricted"
    key_epoch: int = Field(default=1, ge=1)
    plaintext_payload: str = Field(..., min_length=1, max_length=32768)
    allowed_principals: list[str] = Field(..., min_length=1)
    allow_plaintext_downgrade: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class E2eeVaultUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(..., ge=1)
    rotate_key_epoch: bool = False
    add_principals: list[str] = Field(default_factory=list)
    revoke_principals: list[str] = Field(default_factory=list)
    status_override: Optional[Literal["sealed", "rotated", "locked"]] = None


class E2eeVaultCheckAccessResponse(BaseModel):
    schema_version: str = "contracts.auth.rebac.grpc.v1"
    id: str
    tenant_id: str
    actor_id: str
    allowed: bool
    rebac_decision: str
    allowed_principals: list[str]


class E2eeVaultDecryptResponse(BaseModel):
    schema_version: str = "contracts.auth.rebac.grpc.v1"
    id: str
    tenant_id: str
    vault_name: str
    key_epoch: int
    encryption_algorithm: str = "AES-256-GCM"
    plaintext_payload: str
    ciphertext_sha256: str


class E2eeVaultRunResponse(BaseModel):
    schema_version: str = "contracts.auth.rebac.grpc.v1"
    id: str
    tenant_id: str
    idempotency_key: str
    status: str
    version: int
    audit_checksum: str
    vault_name: str
    classification: str
    key_epoch: int
    ciphertext_b64: str
    nonce_b64: str
    ciphertext_sha256: str
    encryption_algorithm: str = "AES-256-GCM"
    allowed_principals: list[str]
    rebac_decision: str = "allow"
    replayed: bool = False
    degraded: bool = False
    latency_ms: float
    created_at: str
    updated_at: str


class E2eeVaultListResponse(BaseModel):
    schema_version: str = "contracts.auth.rebac.grpc.v1"
    tenant_id: str
    items: list[E2eeVaultRunResponse]
    total: int
