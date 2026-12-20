"""SurrealDB repository, isolate manifest compiler, and SSRF guard for R41-F08."""

from __future__ import annotations

import ipaddress
import re
from typing import Optional
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from core.zotero_obsidian_notion.zotero_obsidian_notion_sync_mcp_api_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    SyncItemInput,
)
from open_notebook.exceptions import InvalidInputError

_BLOCKED_HOSTS = frozenset(
    {"localhost", "127.0.0.1", "::1", "0.0.0.0", "metadata.google.internal"}
)
_HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def validate_endpoint_url(url: Optional[str]) -> Optional[str]:
    """Validate optional connector/MCP endpoint URL against SSRF targets."""
    if url is None or not url.strip():
        return None
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise InvalidInputError(
            "Endpoint URL must use http or https with a valid hostname."
        )
    host = parsed.hostname.lower().strip(".")
    if host in _BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        raise InvalidInputError(
            f"Endpoint URL host '{host}' is blocked by SSRF policy."
        )
    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise InvalidInputError(
                f"Endpoint URL IP '{host}' is blocked by SSRF policy."
            )
    except ValueError:
        pass
    return cleaned


def compile_isolate_manifest(
    connector: str,
    abi_version: str,
    capabilities: list[str],
    cpu_quota_ms: int,
    memory_quota_mb: int,
    items: list[SyncItemInput],
) -> tuple[list[str], int, str]:
    """Validate sync items and compile a deterministic isolate manifest digest.

    Returns `(granted_capabilities, synced_item_count, isolate_manifest_digest)`.
    Raises `InvalidInputError` on empty items/capabilities, duplicate `external_id`,
    or non-hex `content_sha256`.
    """
    if not capabilities:
        raise InvalidInputError("At least one capability must be granted.")
    if not items:
        raise InvalidInputError("At least one sync item is required.")

    seen_ids: set[str] = set()
    normalized_items: list[dict[str, object]] = []
    for item in items:
        if item.external_id in seen_ids:
            raise InvalidInputError(
                f"Duplicate sync item external_id: '{item.external_id}'."
            )
        if not _HEX64_RE.match(item.content_sha256):
            raise InvalidInputError(
                f"Invalid content_sha256 for item '{item.external_id}': "
                "must be 64 hexadecimal characters."
            )
        seen_ids.add(item.external_id)
        normalized_items.append(
            {
                "external_id": item.external_id,
                "title": item.title,
                "content_sha256": item.content_sha256.lower(),
                "tags": sorted(set(item.tags)),
            }
        )

    normalized_items.sort(key=lambda entry: str(entry["external_id"]))
    granted_capabilities = sorted(set(capabilities))
    digest = sha256_hex(
        canonical_json(
            {
                "connector": connector,
                "abi_version": abi_version,
                "granted_capabilities": granted_capabilities,
                "cpu_quota_ms": cpu_quota_ms,
                "memory_quota_mb": memory_quota_mb,
                "items": normalized_items,
            }
        )
    )
    return granted_capabilities, len(normalized_items), digest


class KnowledgeSyncRepository(SurrealStateRepository):
    """Live SurrealDB state repository for `adv_notebook_core_f08_state_f08`."""

    def __init__(self) -> None:
        super().__init__(table_name=ENTITY_TABLE, feature_id=FEATURE_ID)
