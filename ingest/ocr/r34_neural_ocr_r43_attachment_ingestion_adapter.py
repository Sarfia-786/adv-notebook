"""SurrealDB repository, SSRF guard, and OCR routing/table helpers for R41-F30."""

from __future__ import annotations

import ipaddress
import math
from typing import Optional
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from ingest.ocr.r34_neural_ocr_r43_attachment_ingestion_schema import (
    FEATURE_ID,
    TABLE_NAME,
    OcrEngine,
    WordBoxInput,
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

_ROW_Y_PROXIMITY_THRESHOLD: float = 0.03


def validate_attachment_url(url: str, *, field_name: str = "attachment_url") -> str:
    """Validate optional attachment URL against SSRF policy."""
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


def validate_word_boxes(words: list[WordBoxInput]) -> None:
    """Verify every word bounding box has 4 ordered finite coords in [0.0, 1.0]."""
    for idx, word in enumerate(words):
        if len(word.bbox) != 4:
            raise InvalidInputError(
                f"words[{idx}].bbox must contain exactly 4 coordinates [x1, y1, x2, y2]."
            )
        for coord_idx, coord in enumerate(word.bbox):
            if not math.isfinite(coord) or coord < 0.0 or coord > 1.0:
                raise InvalidInputError(
                    f"words[{idx}].bbox[{coord_idx}]={coord} must be within [0.0, 1.0]."
                )
        x1, y1, x2, y2 = word.bbox
        if x1 > x2:
            raise InvalidInputError(f"words[{idx}].bbox x1={x1} must be <= x2={x2}.")
        if y1 > y2:
            raise InvalidInputError(f"words[{idx}].bbox y1={y1} must be <= y2={y2}.")


def compute_mean_confidence(words: list[WordBoxInput]) -> float:
    """Compute rounded mean OCR confidence across word boxes."""
    if not words:
        raise InvalidInputError("words must not be empty.")
    return round(sum(w.confidence for w in words) / float(len(words)), 4)


def select_ocr_engine(words: list[WordBoxInput]) -> OcrEngine:
    """Route OCR engine based on mean word-box confidence."""
    mean_conf = compute_mean_confidence(words)
    if mean_conf >= 0.90:
        return "tesseract"
    if mean_conf >= 0.78:
        return "surya"
    if mean_conf >= 0.60:
        return "paddleocr"
    return "minicpm_v"


def _escape_md_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").replace("\r", " ").strip()


def _cluster_words_into_rows(
    words: list[WordBoxInput],
    *,
    y_threshold: float = _ROW_Y_PROXIMITY_THRESHOLD,
) -> list[list[WordBoxInput]]:
    """Cluster words by page and Y-coordinate proximity, sorting each row by X."""
    pages: dict[int, list[WordBoxInput]] = {}
    for word in words:
        pages.setdefault(word.page, []).append(word)

    clustered_rows: list[list[WordBoxInput]] = []
    for page_num in sorted(pages.keys()):
        page_words = sorted(
            pages[page_num], key=lambda w: (w.bbox[1], w.bbox[0], w.text)
        )
        rows: list[tuple[float, list[WordBoxInput]]] = []
        for word in page_words:
            y = word.bbox[1]
            if rows and abs(y - rows[-1][0]) <= y_threshold:
                rows[-1][1].append(word)
            else:
                rows.append((y, [word]))
        for _row_y, row_words in rows:
            clustered_rows.append(sorted(row_words, key=lambda w: (w.bbox[0], w.text)))
    return clustered_rows


def synthesize_markdown_table(
    words: list[WordBoxInput],
    table_headers: list[str],
) -> str:
    """Synthesize a deterministic Markdown table clustered by Y proximity and X order."""
    sorted_words = sorted(words, key=lambda w: (w.page, w.bbox[1], w.bbox[0], w.text))
    cleaned_headers = [_escape_md_cell(h) for h in table_headers if h.strip()]

    if cleaned_headers:
        num_cols = len(cleaned_headers)
        lines: list[str] = [
            "| " + " | ".join(cleaned_headers) + " |",
            "| " + " | ".join("---" for _ in cleaned_headers) + " |",
        ]
        for row_words in _cluster_words_into_rows(sorted_words):
            cells = [_escape_md_cell(w.text) for w in row_words]
            if len(cells) > num_cols:
                cells = cells[: num_cols - 1] + [" ".join(cells[num_cols - 1 :])]
            while len(cells) < num_cols:
                cells.append("")
            lines.append("| " + " | ".join(cells) + " |")
        return "\n".join(lines)

    default_lines: list[str] = [
        "| Page | Text | Confidence |",
        "| --- | --- | --- |",
    ]
    for word in sorted_words:
        default_lines.append(
            f"| {word.page} | {_escape_md_cell(word.text)} | {word.confidence:.4f} |"
        )
    return "\n".join(default_lines)


def compute_ocr_digest(
    *,
    tenant_id: str,
    attachment_name: str,
    mime_type: str,
    page_count: int,
    selected_engine: str,
    mean_confidence: float,
    word_count: int,
    markdown_table: str,
    attachment_url: Optional[str] = None,
) -> str:
    """Compute canonical SHA-256 digest of an OCR extraction artifact."""
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "attachment_name": attachment_name,
                "mime_type": mime_type,
                "page_count": page_count,
                "selected_engine": selected_engine,
                "mean_confidence": mean_confidence,
                "word_count": word_count,
                "markdown_table": markdown_table,
                "attachment_url": attachment_url,
            }
        )
    )


class NeuralOcrIngestRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F30 neural OCR & attachment ingestion jobs."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
