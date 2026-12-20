"""SurrealDB repository and real slide-deck compilation/export engine for R41-F52."""

from __future__ import annotations

import html
import io
import json
import re
from typing import Any

from core.prod_kernel import SurrealStateRepository, sha256_hex
from open_notebook.exceptions import InvalidInputError
from research.slide_briefing_decks.cited_audio_to_visual_slide_briefing_deck_schema import (
    FEATURE_ID,
    CompiledSlideFrame,
    SlideFrameInput,
)

TABLE_NAME = "adv_notebook_slide_briefing_decks_f52"
_WORD_RE = re.compile(r"\S+")


def count_slide_words(headline: str, bullets: list[str]) -> int:
    text = f"{headline} {' '.join(bullets)}"
    return len(_WORD_RE.findall(text))


def compile_and_validate_slides(
    slides: list[SlideFrameInput],
    *,
    max_words_per_slide: int,
    strict_word_cap: bool,
    auto_condense: bool,
) -> tuple[list[CompiledSlideFrame], int, int, int]:
    """Validate monotonic audio timeline, citations, and max_words_per_slide cap.

    Returns (compiled_slides, condensed_count, total_citations, total_audio_duration_ms).
    """
    ordered = sorted(slides, key=lambda s: s.slide_index)
    seen_indices: set[int] = set()
    prev_end = -1
    compiled: list[CompiledSlideFrame] = []
    condensed_count = 0
    total_citations = 0

    for slide in ordered:
        if slide.slide_index in seen_indices:
            raise InvalidInputError(
                f"Duplicate slide_index {slide.slide_index} in slide deck."
            )
        seen_indices.add(slide.slide_index)

        if slide.audio_end_ms <= slide.audio_start_ms:
            raise InvalidInputError(
                f"Slide {slide.slide_index}: audio_end_ms must be greater than audio_start_ms."
            )
        if prev_end >= 0 and slide.audio_start_ms < prev_end:
            raise InvalidInputError(
                f"Slide {slide.slide_index}: audio_start_ms ({slide.audio_start_ms}) overlaps previous slide end ({prev_end})."
            )
        prev_end = slide.audio_end_ms

        cleaned_bullets = [b.strip() for b in slide.bullets if b.strip()]
        if not cleaned_bullets:
            raise InvalidInputError(
                f"Slide {slide.slide_index}: at least one non-empty bullet is required."
            )

        words = count_slide_words(slide.headline, cleaned_bullets)
        condensed = False
        if words > max_words_per_slide:
            if strict_word_cap and not auto_condense:
                raise InvalidInputError(
                    f"Slide {slide.slide_index} has {words} words, exceeding max_words_per_slide={max_words_per_slide}."
                )
            if not auto_condense:
                raise InvalidInputError(
                    f"Slide {slide.slide_index} exceeds {max_words_per_slide} words and auto_condense is disabled."
                )
            headline_words = len(_WORD_RE.findall(slide.headline))
            budget = max(4, max_words_per_slide - headline_words)
            trimmed_bullets: list[str] = []
            remaining = budget
            for bullet in cleaned_bullets:
                if remaining <= 0:
                    break
                tokens = _WORD_RE.findall(bullet)
                if len(tokens) <= remaining:
                    trimmed_bullets.append(" ".join(tokens))
                    remaining -= len(tokens)
                else:
                    trimmed_bullets.append(" ".join(tokens[:remaining]) + "...")
                    remaining = 0
            cleaned_bullets = trimmed_bullets or [cleaned_bullets[0].split()[0]]
            words = count_slide_words(slide.headline, cleaned_bullets)
            condensed = True
            condensed_count += 1

        total_citations += len(slide.source_citations)
        compiled.append(
            CompiledSlideFrame(
                slide_index=slide.slide_index,
                headline=slide.headline.strip(),
                bullets=cleaned_bullets,
                word_count=words,
                condensed=condensed,
                audio_start_ms=slide.audio_start_ms,
                audio_end_ms=slide.audio_end_ms,
                source_citations=slide.source_citations,
            )
        )

    total_audio_duration_ms = max(s.audio_end_ms for s in compiled) if compiled else 0
    return compiled, condensed_count, total_citations, total_audio_duration_ms


def estimate_deck_render_sec(slide_count: int, export_format: str) -> float:
    base_per_slide = {"pdf": 1.85, "html": 0.45, "json": 0.15}.get(export_format, 1.5)
    return round(1.2 + slide_count * base_per_slide, 2)


def render_deck_artifact_bytes(
    *,
    deck_title: str,
    audio_episode_id: str,
    export_format: str,
    slides: list[CompiledSlideFrame],
) -> tuple[bytes, str, str]:
    """Render deterministic PDF, HTML, or JSON briefing deck bytes.

    Returns (artifact_bytes, media_type, sha256_hex).
    """
    if export_format == "json":
        payload = {
            "deck_title": deck_title,
            "audio_episode_id": audio_episode_id,
            "slides": [s.model_dump() for s in slides],
        }
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return raw, "application/json", sha256_hex(raw.decode("utf-8"))

    if export_format == "html":
        sections: list[str] = []
        for s in slides:
            bullet_html = "".join(
                f"<li>{html.escape(bullet)}</li>" for bullet in s.bullets
            )
            cite_html = ", ".join(
                f"[{html.escape(c.source_id)}#{html.escape(c.chunk_id)}]"
                for c in s.source_citations
            )
            sections.append(
                f'<section data-slide="{s.slide_index}" data-start-ms="{s.audio_start_ms}" '
                f'data-end-ms="{s.audio_end_ms}">'
                f"<h2>{s.slide_index}. {html.escape(s.headline)}</h2>"
                f"<ul>{bullet_html}</ul>"
                f"<footer>Sources: {cite_html}</footer></section>"
            )
        doc = (
            "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'/>"
            f"<title>{html.escape(deck_title)}</title></head>"
            f"<body><h1>{html.escape(deck_title)}</h1>"
            f"<p>Audio Episode: {html.escape(audio_episode_id)}</p>"
            f"{''.join(sections)}</body></html>"
        )
        raw = doc.encode("utf-8")
        return raw, "text/html; charset=utf-8", sha256_hex(doc)

    # Deterministic PDF-1.4 via ReportLab (invariant=1)
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=landscape(letter), invariant=1)
    c.setTitle(deck_title)
    c.setAuthor("Adv Notebook R41-F52")
    width, height = landscape(letter)
    for s in slides:
        c.setFont("Helvetica-Bold", 18)
        c.drawString(48, height - 64, f"{s.slide_index}. {s.headline[:90]}")
        c.setFont("Helvetica", 10)
        c.drawString(
            48,
            height - 86,
            f"Episode: {audio_episode_id} | Sync: {s.audio_start_ms}ms - {s.audio_end_ms}ms | Words: {s.word_count}",
        )
        y = height - 124
        c.setFont("Helvetica", 13)
        for bullet in s.bullets:
            c.drawString(60, y, f"- {bullet[:105]}")
            y -= 24
        cite_line = "Sources: " + ", ".join(
            f"{ci.source_id}:{ci.chunk_id}"
            + (f" (p.{ci.page})" if ci.page is not None else "")
            for ci in s.source_citations
        )
        c.setFont("Helvetica-Oblique", 9)
        c.drawString(48, 36, cite_line[:130])
        c.showPage()
    c.save()
    raw = buf.getvalue()
    return raw, "application/pdf", sha256_hex(raw.decode("latin-1"))


class SlideBriefingDeckRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F52 slide briefing decks."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)


def build_export_metadata(
    *,
    deck_title: str,
    audio_episode_id: str,
    export_format: str,
    slides: list[CompiledSlideFrame],
) -> dict[str, Any]:
    raw, media_type, digest = render_deck_artifact_bytes(
        deck_title=deck_title,
        audio_episode_id=audio_episode_id,
        export_format=export_format,
        slides=slides,
    )
    return {
        "media_type": media_type,
        "export_sha256": digest,
        "export_bytes_len": len(raw),
    }
