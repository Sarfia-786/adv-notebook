"""SurrealDB repository and BibTeX/RIS/LaTeX compiler engine for R41-F61."""

from __future__ import annotations

import re
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.publication_export.publication_export_schema import (
    FEATURE_ID,
    TABLE_NAME,
    CitationEntry,
)

_DOI_RE = re.compile(r"^10\.\d{4,9}/[-._;()/:A-Z0-9]+$", re.IGNORECASE)
_LATEX_SPECIALS = [
    ("\\", r"\textbackslash{}"),
    ("&", r"\&"),
    ("%", r"\%"),
    ("$", r"\$"),
    ("#", r"\#"),
    ("_", r"\_"),
    ("{", r"\{"),
    ("}", r"\}"),
]


def _escape_latex(text: str) -> str:
    out = text
    for old, new in _LATEX_SPECIALS:
        out = out.replace(old, new)
    return out


def _escape_bibtex(text: str) -> str:
    return text.replace("{", "").replace("}", "").replace("\n", " ").strip()


def compile_publication_bundle(
    *,
    run_id: str,
    tenant_id: str,
    title: str,
    body_markdown: str,
    citations: list[CitationEntry],
) -> dict[str, Any]:
    """Generate deterministic BibTeX, RIS, and escaped LaTeX with DOI syntax validation."""
    bib_entries: list[str] = []
    ris_entries: list[str] = []
    valid_doi_count = 0
    invalid_doi_keys: list[str] = []

    for cit in citations:
        doi_clean = (cit.doi or "").strip()
        if doi_clean:
            if _DOI_RE.match(doi_clean):
                valid_doi_count += 1
            else:
                invalid_doi_keys.append(cit.cite_key)

        authors_bib = " and ".join(_escape_bibtex(a) for a in cit.authors)
        fields = [
            f"  title = {{{_escape_bibtex(cit.title)}}}",
            f"  author = {{{authors_bib}}}",
            f"  year = {{{cit.year}}}",
        ]
        if cit.venue:
            fields.append(f"  journal = {{{_escape_bibtex(cit.venue)}}}")
        if doi_clean:
            fields.append(f"  doi = {{{doi_clean}}}")
        if cit.isbn:
            fields.append(f"  isbn = {{{cit.isbn.strip()}}}")
        bib_entries.append(f"@article{{{cit.cite_key},\n" + ",\n".join(fields) + "\n}")

        ris_lines = [
            "TY  - JOUR",
            f"TI  - {cit.title}",
            *[f"AU  - {a}" for a in cit.authors],
            f"PY  - {cit.year}",
        ]
        if cit.venue:
            ris_lines.append(f"JO  - {cit.venue}")
        if doi_clean:
            ris_lines.append(f"DO  - {doi_clean}")
        ris_lines.append("ER  - ")
        ris_entries.append("\n".join(ris_lines))

    bibtex_content = "\n\n".join(bib_entries)
    ris_content = "\n\n".join(ris_entries)
    latex_content = (
        "\\documentclass{article}\n"
        "\\usepackage[utf8]{inputenc}\n"
        f"\\title{{{_escape_latex(title)}}}\n"
        "\\begin{document}\n"
        "\\maketitle\n"
        f"{_escape_latex(body_markdown)}\n"
        "\\end{document}\n"
    )
    export_sha256 = sha256_hex(f"{bibtex_content}\n{ris_content}\n{latex_content}")
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "bibtex_content": bibtex_content,
        "ris_content": ris_content,
        "latex_content": latex_content,
        "valid_doi_count": valid_doi_count,
        "invalid_doi_keys": invalid_doi_keys,
        "export_sha256": export_sha256,
    }


class PublicationExportRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F61."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
