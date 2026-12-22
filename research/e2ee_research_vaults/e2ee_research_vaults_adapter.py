"""SurrealDB repository and real AES-256-GCM + blind-index engine for R41-F69."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.prod_kernel import SurrealStateRepository, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.e2ee_research_vaults.e2ee_research_vaults_schema import (
    FEATURE_ID,
    TABLE_NAME,
)


def _decode_aes256_key(key_b64: str) -> bytes:
    try:
        raw = base64.b64decode(key_b64, validate=True)
    except Exception as exc:
        raise InvalidInputError("Invalid base64 client AES-256 key.") from exc
    if len(raw) != 32:
        raise InvalidInputError(
            f"AES-256-GCM requires a 32-byte key (got {len(raw)} bytes)."
        )
    return raw


def seal_e2ee_vault_payload(
    *,
    run_id: str,
    tenant_id: str,
    plaintext_utf8: str,
    client_key_b64: str,
    aad: str = "",
    index_terms: list[str] | None = None,
) -> dict[str, Any]:
    """Seal payload with real AES-256-GCM and build HMAC-SHA256 blind index hashes."""
    key = _decode_aes256_key(client_key_b64)
    nonce = os.urandom(12)
    aad_bytes = f"{tenant_id}:{run_id}:{aad}".encode("utf-8")
    ct = AESGCM(key).encrypt(nonce, plaintext_utf8.encode("utf-8"), aad_bytes)

    blind_key = hashlib.sha256(key + b":blind-index").digest()
    blind_index_hashes = sorted(
        {
            hmac.new(
                blind_key,
                term.strip().lower().encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            for term in (index_terms or [])
            if term.strip()
        }
    )
    nonce_b64 = base64.b64encode(nonce).decode("ascii")
    ct_b64 = base64.b64encode(ct).decode("ascii")
    envelope_sha256 = sha256_hex(f"{nonce_b64}:{ct_b64}:{','.join(blind_index_hashes)}")
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "algorithm": "AES-256-GCM",
        "nonce_b64": nonce_b64,
        "ciphertext_b64": ct_b64,
        "blind_index_hashes": blind_index_hashes,
        "zero_server_plaintext": True,
        "envelope_sha256": envelope_sha256,
    }


def open_e2ee_vault_payload(
    *,
    run_id: str,
    tenant_id: str,
    nonce_b64: str,
    ciphertext_b64: str,
    client_key_b64: str,
    aad: str = "",
) -> str:
    """Decrypt a sealed AES-256-GCM vault envelope on the client/TEE side."""
    key = _decode_aes256_key(client_key_b64)
    nonce = base64.b64decode(nonce_b64, validate=True)
    ct = base64.b64decode(ciphertext_b64, validate=True)
    aad_bytes = f"{tenant_id}:{run_id}:{aad}".encode("utf-8")
    return AESGCM(key).decrypt(nonce, ct, aad_bytes).decode("utf-8")


class E2eeResearchVaultRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F69."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
