"""SurrealDB repository, SSRF partner guard, and capability handshake signer for R41-F37."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, canonical_json
from enterprise.federation.cross_org_federated_sharing_data_marketplace_schema import (
    FEATURE_ID,
    TABLE_NAME,
)
from open_notebook.exceptions import InvalidInputError

_BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})
ALLOWED_FEDERATION_CAPABILITIES = frozenset(
    {
        "read:dataset",
        "read:notebook_summary",
        "verify:citations",
        "subscribe:cloudevents",
        "exchange:vdr_manifest",
    }
)


def validate_partner_endpoint_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise InvalidInputError("partner_endpoint_url must be a valid https:// URL.")
    host = parsed.hostname.lower().rstrip(".")
    if host in _BLOCKED_HOSTS or host.endswith((".local", ".internal", ".localhost")):
        raise InvalidInputError(f"SSRF blocked for partner_endpoint_url host '{host}'.")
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
                f"SSRF blocked for non-public IP '{host}' in partner_endpoint_url."
            )
    except ValueError:
        pass
    return url.strip()


def negotiate_federation_capabilities(requested: list[str]) -> list[str]:
    cleaned = sorted({c.strip().lower() for c in requested if c.strip()})
    disallowed = [c for c in cleaned if c not in ALLOWED_FEDERATION_CAPABILITIES]
    if disallowed:
        raise InvalidInputError(
            f"Disallowed federation capabilities requested: {', '.join(disallowed)}."
        )
    if not cleaned:
        raise InvalidInputError("At least one federation capability is required.")
    return cleaned


def sign_federation_handshake(
    *,
    tenant_id: str,
    partner_org_id: str,
    partner_endpoint_url: str,
    capabilities: list[str],
) -> str:
    secret = os.getenv("OPEN_NOTEBOOK_ENCRYPTION_KEY", "").strip()
    if not secret:
        raise InvalidInputError(
            "OPEN_NOTEBOOK_ENCRYPTION_KEY is required for federation handshake signing."
        )
    payload = canonical_json(
        {
            "tenant_id": tenant_id,
            "partner_org_id": partner_org_id,
            "partner_endpoint_url": partner_endpoint_url,
            "capabilities": capabilities,
        }
    )
    return hmac.new(
        secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()


class FederationLinkRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F37 cross-org federation links."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
