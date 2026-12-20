"""SurrealDB repository, SSRF source URL guard, and chunk manifest builder for R41-F42."""

from __future__ import annotations

import ipaddress
import math
from typing import Any, Optional
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.large_file_ocr.large_file_streaming_splitter_r34_ocr_bridge_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

_BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})


def validate_remote_source_url(url: Optional[str]) -> Optional[str]:
    if url is None or not url.strip():
        return None
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise InvalidInputError("remote_source_url must be a valid https:// URL.")
    host = parsed.hostname.lower().rstrip(".")
    if host in _BLOCKED_HOSTS or host.endswith((".local", ".internal", ".localhost")):
        raise InvalidInputError(f"SSRF blocked for remote_source_url host '{host}'.")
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
                f"SSRF blocked for non-public IP '{host}' in remote_source_url."
            )
    except ValueError:
        pass
    return url.strip()


def plan_streaming_chunks(
    *,
    tenant_id: str,
    filename: str,
    total_pages: int,
    chunk_pages: int,
) -> tuple[int, str]:
    if ".." in filename or "/" in filename or "\\" in filename:
        raise InvalidInputError(
            "filename must be a safe basename without path traversal."
        )
    total_chunks = max(1, math.ceil(total_pages / chunk_pages))
    digest = sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "filename": filename,
                "total_pages": total_pages,
                "chunk_pages": chunk_pages,
                "total_chunks": total_chunks,
            }
        )
    )
    return total_chunks, digest


def plan_streaming_page_batches(
    *,
    run_id: str,
    tenant_id: str,
    file_name: str,
    total_bytes: int,
    total_pages: int,
    pages_per_batch: int,
    purge_temp_chunks: bool = True,
) -> dict[str, Any]:
    """Partition total_pages and total_bytes into non-overlapping deterministic OCR batches."""
    if ".." in file_name or "/" in file_name or "\\" in file_name:
        raise InvalidInputError(
            "file_name must be a safe basename without path traversal."
        )
    if total_bytes < 1:
        raise InvalidInputError("total_bytes must be >= 1.")
    if total_pages < 1:
        raise InvalidInputError("total_pages must be >= 1.")
    if pages_per_batch < 1:
        raise InvalidInputError("pages_per_batch must be >= 1.")

    batch_count = max(1, math.ceil(total_pages / pages_per_batch))
    batches: list[dict[str, Any]] = []
    byte_cursor = 0

    for idx in range(batch_count):
        start_page = idx * pages_per_batch + 1
        end_page = min(total_pages, start_page + pages_per_batch - 1)
        page_count = end_page - start_page + 1

        if idx == batch_count - 1:
            byte_end = total_bytes
        else:
            byte_end = (end_page * total_bytes) // total_pages
            if byte_end < byte_cursor:
                byte_end = byte_cursor
            if byte_end > total_bytes:
                byte_end = total_bytes

        byte_start = byte_cursor
        byte_size = byte_end - byte_start
        byte_cursor = byte_end

        batch_id = f"{run_id}-b{idx + 1:04d}"
        chunk_sha256 = sha256_hex(
            canonical_json(
                {
                    "run_id": run_id,
                    "tenant_id": tenant_id,
                    "file_name": file_name,
                    "batch_id": batch_id,
                    "start_page": start_page,
                    "end_page": end_page,
                    "byte_start": byte_start,
                    "byte_end": byte_end,
                }
            )
        )
        batches.append(
            {
                "batch_id": batch_id,
                "batch_index": idx + 1,
                "start_page": start_page,
                "end_page": end_page,
                "page_count": page_count,
                "byte_start": byte_start,
                "byte_end": byte_end,
                "byte_size": byte_size,
                "chunk_sha256": chunk_sha256,
                "temp_chunk_purged": purge_temp_chunks,
            }
        )

    manifest_sha256 = sha256_hex(
        canonical_json(
            {
                "run_id": run_id,
                "tenant_id": tenant_id,
                "file_name": file_name,
                "total_bytes": total_bytes,
                "total_pages": total_pages,
                "pages_per_batch": pages_per_batch,
                "batch_count": len(batches),
                "temp_chunks_purged": purge_temp_chunks,
                "batches": batches,
            }
        )
    )
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "file_name": file_name,
        "batch_count": len(batches),
        "batches": batches,
        "temp_chunks_purged": purge_temp_chunks,
        "manifest_sha256": manifest_sha256,
    }


class LargeFileSplitterRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F42 streaming splitter OCR jobs."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
