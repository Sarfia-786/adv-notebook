"""SurrealDB repository, SSRF guard, and deterministic HTML/PDF renderer for R41-F24."""

from __future__ import annotations

import hashlib
import html
import io
import ipaddress
from typing import Optional
from urllib.parse import urlparse

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from export.pdf.r01_deterministic_pdf_branded_report_export_schema import (
    FEATURE_ID,
    TABLE_NAME,
    ReportSectionInput,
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


def validate_brand_or_callback_url(url: str, *, field_name: str = "url") -> str:
    """Validate optional brand logo or webhook callback URL against SSRF policy."""
    clean = url.strip()
    if not clean:
        raise InvalidInputError(f"{field_name} must not be empty when provided.")
    parsed = urlparse(clean)
    if parsed.scheme not in {"https", "http"}:
        raise InvalidInputError(f"{field_name} must use http:// or https:// scheme.")
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise InvalidInputError(f"{field_name} must include a valid hostname.")
    if (
        hostname in _BLOCKED_HOSTS
        or hostname.endswith(".local")
        or hostname.endswith(".internal")
        or hostname.endswith(".localhost")
    ):
        raise InvalidInputError(
            f"{field_name} host '{hostname}' is blocked by SSRF policy."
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
            f"{field_name} IP '{hostname}' is blocked by SSRF policy."
        )
    return clean


def serialize_report_ast_to_html(
    *,
    report_title: str,
    template_theme: str,
    pdf_standard: str,
    sections: list[ReportSectionInput],
    brand_logo_url: Optional[str] = None,
) -> str:
    """Deterministically serialize report AST sections into escaped, theme-tagged HTML."""
    escaped_title = html.escape(report_title, quote=True)
    escaped_theme = html.escape(template_theme, quote=True)
    escaped_standard = html.escape(pdf_standard, quote=True)
    logo_html = ""
    if brand_logo_url:
        escaped_logo = html.escape(brand_logo_url, quote=True)
        logo_html = f'<img class="brand-logo" src="{escaped_logo}" alt="Brand Logo" />'

    section_blocks: list[str] = []
    for idx, section in enumerate(sections, start=1):
        escaped_heading = html.escape(section.heading, quote=True)
        escaped_body = html.escape(section.body_markdown, quote=True)
        citations = sorted(set(c.strip() for c in section.citation_ids if c.strip()))
        citations_html = ""
        if citations:
            items = "".join(
                f'<li data-citation-id="{html.escape(cid, quote=True)}">'
                f"{html.escape(cid, quote=True)}</li>"
                for cid in citations
            )
            citations_html = f'<ul class="citations">{items}</ul>'
        section_blocks.append(
            f'<section data-section-index="{idx}">'
            f"<h2>{escaped_heading}</h2>"
            f'<div class="section-body">{escaped_body}</div>'
            f"{citations_html}"
            f"</section>"
        )

    body_content = "".join(section_blocks)
    return (
        "<!DOCTYPE html>"
        f'<html lang="en" data-theme="{escaped_theme}" data-pdf-standard="{escaped_standard}">'
        "<head>"
        '<meta charset="utf-8" />'
        f"<title>{escaped_title}</title>"
        "</head>"
        "<body>"
        f"<header>{logo_html}<h1>{escaped_title}</h1></header>"
        f"<main>{body_content}</main>"
        "</body>"
        "</html>"
    )


def render_deterministic_pdf_bytes(
    *,
    report_title: str,
    template_theme: str,
    pdf_standard: str,
    sections: list[ReportSectionInput],
    brand_logo_url: Optional[str] = None,
) -> bytes:
    """Render real, deterministic %PDF-1.4 binary bytes using ReportLab."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        title=report_title,
        author="Adv Notebook",
        subject=f"{template_theme} ({pdf_standard})",
        invariant=1,
    )
    styles = getSampleStyleSheet()
    meta_style = ParagraphStyle(
        "ReportMeta",
        parent=styles["Normal"],
        fontSize=9,
        spaceAfter=10,
    )
    body_style = ParagraphStyle(
        "ReportBody",
        parent=styles["Normal"],
        fontSize=10,
        leading=14,
        spaceAfter=8,
    )
    story: list[object] = [
        Paragraph(html.escape(report_title), styles["Title"]),
        Paragraph(
            html.escape(f"Theme: {template_theme} | Standard: {pdf_standard}"),
            meta_style,
        ),
    ]
    if brand_logo_url:
        story.append(
            Paragraph(html.escape(f"Brand Logo: {brand_logo_url}"), meta_style)
        )
    story.append(Spacer(1, 12))

    for idx, section in enumerate(sections, start=1):
        story.append(
            Paragraph(html.escape(f"{idx}. {section.heading}"), styles["Heading2"])
        )
        body_text = html.escape(section.body_markdown).replace("\n", "<br/>")
        story.append(Paragraph(body_text, body_style))
        citations = sorted(set(c.strip() for c in section.citation_ids if c.strip()))
        if citations:
            story.append(
                Paragraph(
                    html.escape(f"Citations: {', '.join(citations)}"),
                    meta_style,
                )
            )
        story.append(Spacer(1, 8))

    doc.build(story)  # type: ignore[arg-type]
    return buffer.getvalue()


def compute_deterministic_pdf_digest(
    *,
    tenant_id: str,
    report_title: str,
    template_theme: str,
    pdf_standard: str,
    rendered_html: str,
    section_count: int,
    citation_count: int,
    brand_logo_url: Optional[str] = None,
    pdf_bytes: Optional[bytes] = None,
) -> str:
    """Compute SHA-256 digest of rendered PDF bytes (or canonical metadata fallback)."""
    if pdf_bytes is not None:
        return hashlib.sha256(pdf_bytes).hexdigest()
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "report_title": report_title,
                "template_theme": template_theme,
                "pdf_standard": pdf_standard,
                "rendered_html": rendered_html,
                "section_count": section_count,
                "citation_count": citation_count,
                "brand_logo_url": brand_logo_url,
            }
        )
    )


class PdfExportRepository(SurrealStateRepository):
    """Live SurrealDB repository for `adv_notebook_document_export_jobs_f24`."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
