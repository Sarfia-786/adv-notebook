"""SurrealDB repository, SSRF guard, and deterministic partition planner for R41-F17."""

from __future__ import annotations

import hashlib
import ipaddress
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from db.storage.postgres_object_store_partitioning_backup_schema import (
    FEATURE_ID,
    TABLE_NAME,
)
from open_notebook.exceptions import InvalidInputError

_BLOCKED_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata",
}


def validate_object_store_uri(uri: str) -> str:
    """Validate object-store backup URI against SSRF (private/loopback/internal hosts)."""
    clean = uri.strip()
    parsed = urlparse(clean)
    if parsed.scheme not in {"https", "http"}:
        raise InvalidInputError("object_store_uri must use http:// or https:// scheme.")
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise InvalidInputError("object_store_uri must include a valid hostname.")
    if (
        hostname in _BLOCKED_HOSTS
        or hostname.endswith(".local")
        or hostname.endswith(".internal")
        or hostname.endswith(".localhost")
    ):
        raise InvalidInputError(
            f"object_store_uri host '{hostname}' is blocked by SSRF policy."
        )
    try:
        ip_obj = ipaddress.ip_address(hostname)
    except ValueError:
        ip_obj = None
    if ip_obj is not None and (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        raise InvalidInputError(
            f"object_store_uri IP '{hostname}' is blocked by SSRF policy."
        )
    return clean


def compute_tenant_shard(tenant_id: str, shard_count: int) -> int:
    """Deterministic SHA-256 tenant-hash shard assignment."""
    digest = hashlib.sha256(tenant_id.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % shard_count


def compute_backup_manifest_digest(
    *,
    tenant_id: str,
    partition_key: str,
    object_store_uri: str,
    backup_mode: str,
    retention_days: int,
    estimated_rows: int,
) -> str:
    """Deterministic SHA-256 backup manifest checksum."""
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "partition_key": partition_key,
                "object_store_uri": object_store_uri,
                "backup_mode": backup_mode,
                "retention_days": retention_days,
                "estimated_rows": estimated_rows,
            }
        )
    )


class StoragePartitionRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F17 partition & backup catalog."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
