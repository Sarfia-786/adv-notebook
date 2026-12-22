"""SurrealDB repository and grounded matrix extraction adapter for R41-F59."""

from __future__ import annotations

import csv
import io
import re
from typing import Any

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from research.extraction_tables.extraction_tables_schema import (
    FEATURE_ID,
    TABLE_NAME,
    ExtractionColumnSpec,
    ExtractionDocumentInput,
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def _split_sentences(text: str) -> list[str]:
    return [
        part.strip() for part in _SENTENCE_SPLIT_RE.split(text.strip()) if part.strip()
    ]


def _column_terms(column: ExtractionColumnSpec) -> list[str]:
    cleaned_keywords = [kw.strip().lower() for kw in column.keywords if kw.strip()]
    if cleaned_keywords:
        return cleaned_keywords
    return [column.name.strip().lower()]


def extract_cited_matrix(
    *,
    run_id: str,
    tenant_id: str,
    columns: list[ExtractionColumnSpec],
    documents: list[ExtractionDocumentInput],
) -> dict[str, Any]:
    """Extract a deterministic, source-grounded matrix with explicit N/A for missing cells."""
    column_names = [col.name for col in columns]
    rows: list[dict[str, Any]] = []
    total_cell_count = 0
    missing_cell_count = 0

    csv_buffer = io.StringIO()
    writer = csv.writer(csv_buffer)
    writer.writerow(["doc_id", "title", *column_names])

    for doc in documents:
        sentences = _split_sentences(doc.text)
        row_cells: dict[str, dict[str, Any]] = {}
        csv_row: list[str] = [doc.doc_id, doc.title]

        for col in columns:
            total_cell_count += 1
            terms = _column_terms(col)
            matched_idx: int | None = None
            matched_sentence: str | None = None

            for idx, sentence in enumerate(sentences):
                lowered = sentence.lower()
                if any(term in lowered for term in terms):
                    matched_idx = idx
                    matched_sentence = sentence
                    break

            if matched_sentence is not None and matched_idx is not None:
                cell: dict[str, Any] = {
                    "column": col.name,
                    "value": matched_sentence,
                    "source_id": doc.doc_id,
                    "citation": f"{doc.doc_id}:s{matched_idx}",
                    "span_sha256": sha256_hex(
                        f"{doc.doc_id}|{matched_idx}|{matched_sentence}"
                    ),
                    "grounded": True,
                }
            else:
                missing_cell_count += 1
                cell = {
                    "column": col.name,
                    "value": "N/A",
                    "source_id": doc.doc_id,
                    "citation": "missing_in_source",
                    "span_sha256": sha256_hex(
                        f"{doc.doc_id}|{col.name}|missing_in_source"
                    ),
                    "grounded": False,
                }

            row_cells[col.name] = cell
            csv_row.append(str(cell["value"]))

        rows.append(
            {
                "doc_id": doc.doc_id,
                "title": doc.title,
                "cells": row_cells,
            }
        )
        writer.writerow(csv_row)

    grounded_count = total_cell_count - missing_cell_count
    completeness_ratio = (
        round(grounded_count / total_cell_count, 4) if total_cell_count > 0 else 0.0
    )
    csv_export = csv_buffer.getvalue()
    matrix_sha256 = sha256_hex(
        canonical_json(
            {
                "run_id": run_id,
                "tenant_id": tenant_id,
                "columns": column_names,
                "rows": rows,
            }
        )
    )

    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "columns": column_names,
        "rows": rows,
        "completeness_ratio": completeness_ratio,
        "missing_cell_count": missing_cell_count,
        "total_cell_count": total_cell_count,
        "csv_export": csv_export,
        "matrix_sha256": matrix_sha256,
    }


class ExtractionTableRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F59 structured extraction tables."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
