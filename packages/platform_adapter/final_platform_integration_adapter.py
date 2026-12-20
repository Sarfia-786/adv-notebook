"""SurrealDB repository and HMAC attestation helpers for R41-F40 (P6: StrataIQ Intelligence Cloud)."""

from __future__ import annotations

from api.auth_guard import get_validated_signing_secret
from core.prod_kernel import (
    SurrealStateRepository,
    canonical_json,
    hmac_sha256_hex,
    sha256_hex,
)
from open_notebook.exceptions import InvalidInputError
from packages.platform_adapter.final_platform_integration_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

ALLOWED_PARTICIPATING_REPOS: frozenset[str] = frozenset(
    {"R01", "R03", "R07", "R08", "R16", "R22", "R24", "R30", "R37", "R38", "R41", "R42"}
)

HOP_SLA_THRESHOLD_MS = 25.0
FALLBACK_SLA_THRESHOLD_MS = 500.0


def _get_attestation_key() -> bytes:
    """Return validated HMAC signing secret; fail closed if missing/default/weak."""
    return get_validated_signing_secret()


def validate_participating_repos(participating_repos: list[str]) -> list[str]:
    """Validate and normalize participating repository IDs against the allowed set."""
    if not participating_repos:
        raise InvalidInputError(
            "participating_repos must contain at least one repository."
        )
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in participating_repos:
        repo = raw.strip().upper()
        if repo not in ALLOWED_PARTICIPATING_REPOS:
            raise InvalidInputError(
                f"Unknown participating repo '{raw}'. Allowed: {sorted(ALLOWED_PARTICIPATING_REPOS)}."
            )
        if repo not in seen:
            seen.add(repo)
            normalized.append(repo)
    return normalized


def compute_platform_slas(
    *,
    hop_overhead_ms: float,
    fallback_budget_ms: float,
) -> tuple[bool, bool]:
    """Evaluate P6 hop overhead (< 25ms) and fallback budget (< 500ms) SLAs."""
    hop_sla_met = hop_overhead_ms < HOP_SLA_THRESHOLD_MS
    fallback_sla_met = fallback_budget_ms < FALLBACK_SLA_THRESHOLD_MS
    return hop_sla_met, fallback_sla_met


def compute_binding_attestation_sha256(
    *,
    tenant_id: str,
    platform_id: str,
    participating_repos: list[str],
    zed_token_sha256: str,
    standalone_fallback_enabled: bool,
    hop_overhead_ms: float,
    fallback_budget_ms: float,
) -> str:
    """Compute HMAC-SHA256 binding attestation using validated signing secret."""
    material = canonical_json(
        {
            "tenant_id": tenant_id,
            "platform_id": platform_id,
            "participating_repos": sorted(participating_repos),
            "zed_token_sha256": zed_token_sha256,
            "standalone_fallback_enabled": standalone_fallback_enabled,
            "hop_overhead_ms": hop_overhead_ms,
            "fallback_budget_ms": fallback_budget_ms,
        }
    )
    return hmac_sha256_hex(_get_attestation_key(), material)


def compute_zed_token_sha256(zed_token: str) -> str:
    """Hash a ZedToken with SHA-256 so raw tokens are never persisted."""
    return sha256_hex(zed_token)


class PlatformP6BindingRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F40 P6 StrataIQ platform integration bindings."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
