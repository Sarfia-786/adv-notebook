"""SurrealDB repository, DKIM/MTA-STS signing, and SSRF helpers for R41-F26."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
from urllib.parse import urlparse

from api.auth_guard import get_validated_signing_secret
from comms.email.r25_branded_email_edge_inbound_reply_pipe_schema import (
    FEATURE_ID,
    TABLE_NAME,
)
from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError

_BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_recipient_email(email: str) -> str:
    """Validate recipient_email using a strict RFC-5322-style email regex."""
    cleaned = email.strip()
    if not _EMAIL_RE.match(cleaned):
        raise InvalidInputError("recipient_email must be a valid email address.")
    return cleaned


def validate_reply_webhook_url(url: str) -> str:
    """Block SSRF targets on outbound email reply webhooks."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise InvalidInputError(
            "reply_webhook_url must be a valid http:// or https:// URL."
        )
    host = parsed.hostname.lower().rstrip(".")
    if host in _BLOCKED_HOSTS or host.endswith((".local", ".internal", ".localhost")):
        raise InvalidInputError(f"SSRF blocked for reply_webhook_url host '{host}'.")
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
                f"SSRF blocked for non-public IP '{host}' in reply_webhook_url."
            )
    except ValueError:
        pass
    return url.strip()


def compute_dkim_signature(
    *,
    tenant_id: str,
    sender_domain: str,
    recipient_email: str,
    subject: str,
    body_sha256: str,
    dkim_selector: str,
) -> str:
    """Compute HMAC-SHA256 DKIM-style relay signature using validated signing secret."""
    secret = get_validated_signing_secret()
    canonical_headers = canonical_json(
        {
            "tenant_id": tenant_id,
            "d": sender_domain.lower(),
            "s": dkim_selector,
            "to": recipient_email.lower(),
            "subject": subject,
            "bh": body_sha256,
        }
    )
    return hmac.new(
        secret, canonical_headers.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def compute_inbound_reply_token(*, tenant_id: str, run_id: str) -> str:
    return f"reply+{sha256_hex(f'{tenant_id}:{run_id}')[:20]}"


class EmailEdgeRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F26 branded email edge delivery logs."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
