"""SurrealDB outbox repository, SSRF webhook guard & deterministic outbox builder for R41-F13."""

from __future__ import annotations

import ipaddress
from typing import Any, Optional
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from integrations.n8n.r03_cloudevents_durable_workflow_bridge_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    WorkflowEventInput,
)
from open_notebook.exceptions import InvalidInputError

_BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {"localhost", "localhost.localdomain", "local", "internal"}
)
_BLOCKED_SUFFIXES: tuple[str, ...] = (".localhost", ".local", ".internal")


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    ):
        return True
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        mapped = ip.ipv4_mapped
        return (
            mapped.is_private
            or mapped.is_loopback
            or mapped.is_link_local
            or mapped.is_reserved
            or mapped.is_multicast
            or mapped.is_unspecified
        )
    return False


def validate_webhook_target(url: Optional[str]) -> Optional[str]:
    """Validate optional webhook target URL against SSRF rules.

    Blocks non-http/https schemes, localhost, `.local`/`.internal` domains, and
    private/loopback/link-local/reserved/multicast/unspecified IP literals.
    """
    if url is None:
        return None
    cleaned = url.strip()
    if not cleaned:
        raise InvalidInputError("target_webhook_url cannot be empty.")
    if len(cleaned) > 2048:
        raise InvalidInputError(
            "target_webhook_url exceeds maximum length of 2048 characters."
        )

    parsed = urlparse(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise InvalidInputError(
            f"Unsupported webhook scheme '{parsed.scheme}'; only http and https are allowed."
        )

    raw_host = parsed.hostname
    if not raw_host:
        raise InvalidInputError("target_webhook_url must include a valid hostname.")

    host = raw_host.lower().rstrip(".")
    if not host or host in _BLOCKED_HOSTNAMES or host.endswith(_BLOCKED_SUFFIXES):
        raise InvalidInputError(
            f"Webhook target host '{raw_host}' is blocked by SSRF policy."
        )

    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None

    if ip_obj is not None and _is_blocked_ip(ip_obj):
        raise InvalidInputError(
            f"Webhook target IP '{host}' is blocked by SSRF policy."
        )

    return cleaned


def build_outbox_entries(
    workflow_id: str, events: list[WorkflowEventInput]
) -> tuple[list[dict[str, Any]], str]:
    """Build deterministic CloudEvents outbox entries and compute their SHA-256 digest."""
    entries: list[dict[str, Any]] = []
    for idx, ev in enumerate(events):
        material = canonical_json(
            {
                "workflow_id": workflow_id,
                "index": idx,
                "event_type": ev.event_type,
                "source": ev.source,
                "payload": ev.payload,
            }
        )
        event_id = f"evt-{sha256_hex(material)[:12]}"
        entries.append(
            {
                "event_id": event_id,
                "specversion": "1.0",
                "type": ev.event_type,
                "source": ev.source,
                "subject": workflow_id,
                "datacontenttype": "application/json",
                "data": dict(ev.payload),
                "max_retries": ev.max_retries,
                "delivery_attempts": 0,
                "acknowledged": False,
                "status": "enqueued",
            }
        )

    outbox_digest = sha256_hex(
        canonical_json({"workflow_id": workflow_id, "entries": entries})
    )
    return entries, outbox_digest


class WorkflowBridgeRepository(SurrealStateRepository):
    """Live SurrealDB outbox repository for `adv_notebook_cloudevents_outbox_f13`."""

    def __init__(self) -> None:
        super().__init__(table_name=ENTITY_TABLE, feature_id=FEATURE_ID)
