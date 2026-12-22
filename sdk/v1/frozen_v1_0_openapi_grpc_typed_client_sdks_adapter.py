"""SurrealDB repository and cryptographic grant helpers for R41-F16."""

from __future__ import annotations

import secrets
from typing import Any

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from sdk.v1.frozen_v1_0_openapi_grpc_typed_client_sdks_schema import (
    FEATURE_ID,
    TABLE_NAME,
)


def mint_sdk_api_key_bundle(
    *,
    tenant_id: str,
    grant_name: str,
    contract_semver: str,
) -> tuple[str, str, str, str]:
    """Generate a raw token (returned once to caller), prefix, bound digest, and raw SHA-256."""
    entropy = secrets.token_hex(24)
    raw_token = f"anb_v1_{entropy}"
    key_prefix = raw_token[:14]
    key_sha256 = sha256_hex(f"{tenant_id}:{grant_name}:{contract_semver}:{raw_token}")
    token_sha256 = sha256_hex(raw_token)
    return raw_token, key_prefix, key_sha256, token_sha256


def mint_sdk_api_key_material(
    *,
    tenant_id: str,
    grant_name: str,
    contract_semver: str,
) -> tuple[str, str]:
    """Generate a non-reversible SHA-256 key digest and non-sensitive prefix.

    The raw secret token is never persisted or echoed in stored grant records.
    """
    _, key_prefix, key_sha256, _ = mint_sdk_api_key_bundle(
        tenant_id=tenant_id,
        grant_name=grant_name,
        contract_semver=contract_semver,
    )
    return key_prefix, key_sha256


def compute_schema_freeze_digest(
    *,
    contract_semver: str,
    sdk_targets: list[str],
    openapi_spec_summary: dict[str, Any],
) -> str:
    """Compute a deterministic SHA-256 digest of the frozen v1.0 OpenAPI/gRPC contract."""
    return sha256_hex(
        canonical_json(
            {
                "contract_semver": contract_semver,
                "sdk_targets": sorted(set(sdk_targets)),
                "openapi_spec_summary": openapi_spec_summary,
            }
        )
    )


class SdkV1GrantRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F16 API key grants & SDK freezes."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
