"""SurrealDB repository and HTML-to-Markdown DOM clipper engine for R41-F56."""

from __future__ import annotations

import html
import ipaddress
import re
from typing import Any
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.web_clipper.web_clipper_schema import FEATURE_ID, TABLE_NAME

_NOISE_TAG_RE = re.compile(
    r"<(script|style|nav|footer|aside|noscript|iframe)\b[^>]*>.*?</\1>",
    re.IGNORECASE | re.DOTALL,
)
_HEADING_RE = re.compile(
    r"<h([1-6])\b[^>]*>(.*?)</h\1>",
    re.IGNORECASE | re.DOTALL,
)
_PARA_RE = re.compile(
    r"<(p|li|div|article|section)\b[^>]*>(.*?)</\1>", re.IGNORECASE | re.DOTALL
)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t]+")


def validate_clip_source_url(url: str) -> str:
    """Enforce strict SSRF protection on clipped URLs (https/http only, block loopback/private/link-local)."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise InvalidInputError(f"Blocked unsafe clip URL scheme or host: {cleaned}")
    host = parsed.hostname.lower()
    if host in {"localhost", "metadata.google.internal"} or host.endswith(".local"):
        raise InvalidInputError(f"Blocked internal clip URL host: {host}")
    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
        ):
            raise InvalidInputError(f"Blocked non-public clip URL IP: {host}")
    except ValueError:
        pass
    return cleaned


def clip_html_to_cited_markdown(
    *,
    run_id: str,
    tenant_id: str,
    source_url: str,
    raw_html: str,
    strip_noise: bool = True,
    user_session_only: bool = True,
) -> dict[str, Any]:
    """Strip DOM noise, convert HTML to cited Markdown, and detect SPA shells."""
    safe_url = validate_clip_source_url(source_url)
    working = raw_html or ""
    stripped_blocks = 0

    if strip_noise:

        def _count_strip(_: re.Match[str]) -> str:
            nonlocal stripped_blocks
            stripped_blocks += 1
            return " "

        working = _NOISE_TAG_RE.sub(_count_strip, working)

    def _heading_to_md(match: re.Match[str]) -> str:
        level = int(match.group(1))
        inner = html.unescape(_TAG_RE.sub("", match.group(2))).strip()
        return f"\n{'#' * level} {inner}\n" if inner else ""

    working = _HEADING_RE.sub(_heading_to_md, working)

    def _block_to_md(match: re.Match[str]) -> str:
        tag = match.group(1).lower()
        inner = html.unescape(_TAG_RE.sub(" ", match.group(2)))
        inner = _WS_RE.sub(" ", inner).strip()
        if not inner:
            return ""
        return f"\n- {inner}\n" if tag == "li" else f"\n{inner}\n"

    working = _PARA_RE.sub(_block_to_md, working)
    plain = html.unescape(_TAG_RE.sub(" ", working))
    lines = [_WS_RE.sub(" ", line).strip() for line in plain.splitlines()]
    clean_lines = [line for line in lines if line]
    body_md = "\n\n".join(clean_lines)

    content_sha256 = sha256_hex(f"{safe_url}\n{body_md}")
    citation_anchor = f"[clip:{content_sha256[:8]}]"
    cited_md = (
        f"{body_md}\n\n{citation_anchor} ({safe_url})"
        if body_md
        else f"{citation_anchor} ({safe_url})"
    )
    word_count = len(re.findall(r"\b\w+\b", body_md))
    spa_fallback_recommended = word_count < 15 and (
        'id="root"' in raw_html
        or 'id="__next"' in raw_html
        or "data-reactroot" in raw_html
        or word_count == 0
    )

    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "source_url": safe_url,
        "clean_markdown": cited_md,
        "citation_anchor": citation_anchor,
        "word_count": word_count,
        "stripped_blocks": stripped_blocks,
        "spa_fallback_recommended": spa_fallback_recommended,
        "user_session_only": user_session_only,
        "content_sha256": content_sha256,
    }


class WebClipperRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F56."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
