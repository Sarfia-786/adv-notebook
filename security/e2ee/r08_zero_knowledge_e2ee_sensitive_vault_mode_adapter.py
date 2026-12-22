"""SurrealDB repository and AES-256-GCM crypto adapter for R41-F18."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.prod_kernel import SurrealStateRepository, sha256_hex
from open_notebook.exceptions import ConfigurationError, InvalidInputError
from open_notebook.utils.encryption import DEFAULT_ENCRYPTION_KEY, get_secret_from_env
from security.e2ee.r08_zero_knowledge_e2ee_sensitive_vault_mode_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

AES_GCM_ALGORITHM = "AES-256-GCM"
NONCE_BYTES = 12
MIN_SECRET_LENGTH = 16


def _get_validated_master_kek() -> bytes:
    """Return a 32-byte master KEK derived via SHA-256 from OPEN_NOTEBOOK_ENCRYPTION_KEY.

    Fails closed with ConfigurationError if the secret is missing, uses the public
    default placeholder, or falls below minimum entropy length.
    """
    secret = get_secret_from_env("OPEN_NOTEBOOK_ENCRYPTION_KEY")
    if not secret or not secret.strip():
        raise ConfigurationError(
            "OPEN_NOTEBOOK_ENCRYPTION_KEY is required for E2EE sensitive vault mode."
        )
    cleaned = secret.strip()
    if cleaned == DEFAULT_ENCRYPTION_KEY:
        raise ConfigurationError(
            "OPEN_NOTEBOOK_ENCRYPTION_KEY must not use the public default placeholder."
        )
    if len(cleaned) < MIN_SECRET_LENGTH:
        raise ConfigurationError(
            "OPEN_NOTEBOOK_ENCRYPTION_KEY does not meet minimum entropy length (16 chars)."
        )
    return hashlib.sha256(cleaned.encode("utf-8")).digest()


def derive_tenant_vault_key(tenant_id: str, vault_name: str, key_epoch: int) -> bytes:
    """Derive a 32-byte per-tenant, per-vault, per-epoch AES-256 key via HMAC-SHA256."""
    if key_epoch < 1:
        raise InvalidInputError("E2EE key_epoch must be >= 1.")
    master_kek = _get_validated_master_kek()
    context = f"e2ee-vault:v1:{tenant_id}:{vault_name}:{key_epoch}".encode("utf-8")
    return hmac.new(master_kek, context, hashlib.sha256).digest()


def build_vault_aad(tenant_id: str, vault_name: str, key_epoch: int) -> bytes:
    """Construct canonical AES-GCM Additional Authenticated Data (AAD)."""
    return f"{tenant_id}:{vault_name}:{key_epoch}".encode("utf-8")


def seal_vault_payload(
    *,
    tenant_id: str,
    vault_name: str,
    key_epoch: int,
    plaintext_payload: str,
) -> dict[str, Any]:
    """Seal plaintext using AES-256-GCM with a 96-bit CSPRNG nonce and bound AAD.

    Returns only ciphertext metadata (base64 ciphertext, base64 nonce, SHA-256
    digest of ciphertext, and algorithm identifier). Never returns plaintext or
    raw key material.
    """
    key = derive_tenant_vault_key(tenant_id, vault_name, key_epoch)
    nonce = os.urandom(NONCE_BYTES)
    aad = build_vault_aad(tenant_id, vault_name, key_epoch)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext_payload.encode("utf-8"), aad)
    return {
        "alg": AES_GCM_ALGORITHM,
        "ciphertext_b64": base64.b64encode(ciphertext).decode("ascii"),
        "nonce_b64": base64.b64encode(nonce).decode("ascii"),
        "ciphertext_sha256": sha256_hex(ciphertext),
    }


def unseal_vault_payload(
    *,
    tenant_id: str,
    vault_name: str,
    key_epoch: int,
    ciphertext_b64: str,
    nonce_b64: str,
) -> str:
    """Decrypt an AES-256-GCM vault ciphertext using the bound key epoch and AAD."""
    key = derive_tenant_vault_key(tenant_id, vault_name, key_epoch)
    aad = build_vault_aad(tenant_id, vault_name, key_epoch)
    try:
        nonce = base64.b64decode(nonce_b64)
        ciphertext = base64.b64decode(ciphertext_b64)
        recovered_bytes = AESGCM(key).decrypt(nonce, ciphertext, aad)
    except Exception as exc:
        raise InvalidInputError(
            "Unable to decrypt or authenticate vault ciphertext."
        ) from exc
    return recovered_bytes.decode("utf-8")


def rotate_vault_envelope(
    *,
    tenant_id: str,
    vault_name: str,
    old_key_epoch: int,
    new_key_epoch: int,
    ciphertext_b64: str,
    nonce_b64: str,
) -> dict[str, Any]:
    """Re-seal an existing vault ciphertext under a new key epoch without exposing plaintext."""
    if new_key_epoch <= old_key_epoch:
        raise InvalidInputError(
            "New key_epoch must be strictly greater than old_key_epoch."
        )
    old_key = derive_tenant_vault_key(tenant_id, vault_name, old_key_epoch)
    old_aad = build_vault_aad(tenant_id, vault_name, old_key_epoch)
    try:
        nonce = base64.b64decode(nonce_b64)
        ciphertext = base64.b64decode(ciphertext_b64)
        recovered_bytes = AESGCM(old_key).decrypt(nonce, ciphertext, old_aad)
    except Exception as exc:
        raise InvalidInputError(
            "Unable to verify existing vault ciphertext during key epoch rotation."
        ) from exc

    new_key = derive_tenant_vault_key(tenant_id, vault_name, new_key_epoch)
    new_nonce = os.urandom(NONCE_BYTES)
    new_aad = build_vault_aad(tenant_id, vault_name, new_key_epoch)
    new_ciphertext = AESGCM(new_key).encrypt(new_nonce, recovered_bytes, new_aad)
    return {
        "alg": AES_GCM_ALGORITHM,
        "ciphertext_b64": base64.b64encode(new_ciphertext).decode("ascii"),
        "nonce_b64": base64.b64encode(new_nonce).decode("ascii"),
        "ciphertext_sha256": sha256_hex(new_ciphertext),
    }


class E2eeVaultRepository(SurrealStateRepository):
    """Live SurrealDB repository for `adv_notebook_security_audit_ledger_f18`."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
