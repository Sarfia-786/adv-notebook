"""SurrealDB repository, SCIM-to-ReBAC tuple mapper, and issuer SSRF guard for R41-F27."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from enterprise.sso.sso_saml_oidc_scim_immutable_audit_log_schema import (
    FEATURE_ID,
    TABLE_NAME,
)
from open_notebook.exceptions import InvalidInputError

_BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})


def validate_idp_issuer_url(url: str) -> str:
    """Enforce HTTPS and block SSRF targets on SAML/OIDC IdP issuer URLs."""
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise InvalidInputError("IdP issuer_url must be a valid https:// URL.")
    host = parsed.hostname.lower().rstrip(".")
    if host in _BLOCKED_HOSTS or host.endswith((".local", ".internal", ".localhost")):
        raise InvalidInputError(f"SSRF blocked for IdP issuer_url host '{host}'.")
    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
        ):
            raise InvalidInputError(
                f"SSRF blocked for non-public IP '{host}' in issuer_url."
            )
    except ValueError:
        pass
    return url.strip()


def map_scim_group_to_rebac_tuples(
    *,
    tenant_id: str,
    target_resource: str,
    rebac_relation: str,
    member_ids: list[str],
) -> list[str]:
    """Deterministically map SCIM group members to R22 AuthZed ReBAC tuples."""
    clean_members = sorted({m.strip() for m in member_ids if m.strip()})
    return [
        f"tenant/{tenant_id}/{target_resource}#{rebac_relation}@{member}"
        for member in clean_members
    ]


def compute_audit_chain_digest(
    *,
    previous_digest: str,
    scim_group_id: str,
    tuples: list[str],
) -> str:
    return sha256_hex(
        canonical_json(
            {
                "previous_digest": previous_digest,
                "scim_group_id": scim_group_id,
                "tuples": tuples,
            }
        )
    )


class EnterpriseSsoRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F27 SSO/SCIM sync & immutable audit logs."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
