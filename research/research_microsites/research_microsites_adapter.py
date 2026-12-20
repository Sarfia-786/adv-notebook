"""SurrealDB repository and branded read-only HTML microsite builder for R41-F65."""

from __future__ import annotations

import html
import json
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.research_microsites.research_microsites_schema import (
    FEATURE_ID,
    TABLE_NAME,
    MicrositeSourceItem,
)

VALID_ACCESS_MODES: frozenset[str] = frozenset({"sso", "password", "signed_link"})


def build_branded_microsite(
    *,
    run_id: str,
    tenant_id: str,
    title: str,
    brand_name: str,
    access_mode: str,
    sources: list[MicrositeSourceItem],
) -> dict[str, Any]:
    """Render an XSS-safe, read-only branded HTML microsite from opt-in public sources only."""
    normalized_mode = access_mode.strip().lower()
    if normalized_mode not in VALID_ACCESS_MODES:
        raise InvalidInputError(
            f"Invalid access_mode '{access_mode}'. Must be one of: "
            + ", ".join(sorted(VALID_ACCESS_MODES))
        )

    public_sources = [src for src in sources if src.public_opt_in]
    excluded_private_source_ids = [
        src.source_id for src in sources if not src.public_opt_in
    ]
    published_source_ids = [src.source_id for src in public_sources]

    escaped_title = html.escape(title, quote=True)
    escaped_brand = html.escape(brand_name, quote=True)
    escaped_mode = html.escape(normalized_mode, quote=True)

    article_blocks: list[str] = []
    for src in public_sources:
        escaped_src_id = html.escape(src.source_id, quote=True)
        escaped_src_title = html.escape(src.title, quote=True)
        escaped_src_excerpt = html.escape(src.excerpt, quote=True)
        article_blocks.append(
            f'    <article data-source-id="{escaped_src_id}">\n'
            f"      <h2>{escaped_src_title}</h2>\n"
            f"      <p>{escaped_src_excerpt}</p>\n"
            f"    </article>"
        )

    body_content = (
        "\n".join(article_blocks)
        if article_blocks
        else "    <p>No public opt-in sources selected for publication.</p>"
    )

    rendered_html = (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8" />\n'
        f"  <title>{escaped_title} | {escaped_brand}</title>\n"
        "</head>\n"
        f'<body data-readonly="true" data-access-mode="{escaped_mode}">\n'
        "  <header>\n"
        f"    <span>{escaped_brand}</span>\n"
        f"    <h1>{escaped_title}</h1>\n"
        "  </header>\n"
        "  <main>\n"
        f"{body_content}\n"
        "  </main>\n"
        "</body>\n"
        "</html>"
    )

    digest_input = json.dumps(
        {
            "access_gate_mode": normalized_mode,
            "brand_name": brand_name,
            "published_source_ids": published_source_ids,
            "rendered_html": rendered_html,
            "title": title,
        },
        sort_keys=True,
    )
    microsite_sha256 = sha256_hex(digest_input)

    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "title": title,
        "brand_name": brand_name,
        "access_gate_mode": normalized_mode,
        "rendered_html": rendered_html,
        "published_source_ids": published_source_ids,
        "excluded_private_source_ids": excluded_private_source_ids,
        "microsite_sha256": microsite_sha256,
    }


class ResearchMicrositeRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F65."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
