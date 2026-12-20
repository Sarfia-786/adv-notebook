"""Repository adapter and deterministic grounding helpers for R41-F04."""

from __future__ import annotations

import importlib
import ipaddress
from typing import Callable, Optional
from urllib.parse import urlparse

from core.clickable.clickable_r01_pdf_bounding_citations_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    GroundedCitationSpan,
    PdfSpanInput,
)
from core.prod_kernel import (
    DEFAULT_CONNECT_TIMEOUT_MS,
    DEFAULT_SYNC_TIMEOUT_MS,
    SurrealStateRepository,
    canonical_json,
    sha256_hex,
)
from open_notebook.exceptions import InvalidInputError

_BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
        "metadata.goog",
        "169.254.169.254",
        "0.0.0.0",
        "::1",
        "::",
    }
)
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal")


def _load_external_url_validator() -> Optional[Callable[[str], object]]:
    try:
        mod = importlib.import_module("open_notebook.utils.network")
    except Exception:
        return None
    validator = getattr(mod, "validate_url", None)
    return validator if callable(validator) else None


class PdfCitationRepository(SurrealStateRepository):
    """SurrealDB repository bound to `adv_notebook_core_f04_state_f04` for R41-F04."""

    def __init__(
        self,
        *,
        connect_timeout_ms: int = DEFAULT_CONNECT_TIMEOUT_MS,
        sync_timeout_ms: int = DEFAULT_SYNC_TIMEOUT_MS,
        max_retries: int = 3,
    ) -> None:
        super().__init__(
            table_name=ENTITY_TABLE,
            feature_id=FEATURE_ID,
            connect_timeout_ms=connect_timeout_ms,
            sync_timeout_ms=sync_timeout_ms,
            max_retries=max_retries,
        )


def validate_callback_url(url: Optional[str]) -> Optional[str]:
    """Validate optional webhook callback URL against SSRF vectors."""
    if url is None:
        return None

    cleaned = url.strip()
    if not cleaned:
        raise InvalidInputError("webhook_url must not be empty when provided.")

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise InvalidInputError(
            f"Unsupported webhook_url scheme '{scheme or 'missing'}'; only http/https allowed."
        )

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise InvalidInputError("webhook_url must include a valid hostname.")

    if hostname in _BLOCKED_HOSTNAMES or hostname.endswith(_BLOCKED_SUFFIXES):
        raise InvalidInputError(
            f"webhook_url host '{hostname}' is blocked by SSRF policy."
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
            f"webhook_url IP '{hostname}' is in a restricted range."
        )

    external_validator = _load_external_url_validator()
    if external_validator is not None:
        try:
            result = external_validator(cleaned)
        except InvalidInputError:
            raise
        except Exception as exc:
            raise InvalidInputError(
                f"webhook_url failed network validation: {exc}"
            ) from exc
        if result is False:
            raise InvalidInputError("webhook_url rejected by network SSRF validator.")

    return cleaned


def calibrate_and_ground_spans(
    source_id: str,
    document_sha256: str,
    spans: list[PdfSpanInput],
    min_confidence: float,
) -> tuple[list[GroundedCitationSpan], int]:
    """Calibrate span confidence, compute SHA-256 grounding hashes, and filter spans."""
    if not source_id.strip():
        raise InvalidInputError("source_id must not be empty.")

    grounded: list[GroundedCitationSpan] = []
    filtered_count = 0

    for span in spans:
        bbox = [
            round(span.x0, 6),
            round(span.y0, 6),
            round(span.x1, 6),
            round(span.y1, 6),
        ]
        calibrated_confidence = round(
            min(
                0.999,
                max(
                    0.001,
                    0.15 + 0.8 * span.raw_score * min(1.0, len(span.quote) / 20.0),
                ),
            ),
            4,
        )
        grounding_material = canonical_json(
            {
                "document_sha256": document_sha256,
                "page": span.page,
                "bbox": bbox,
                "quote": span.quote,
            }
        )
        grounding_sha256 = sha256_hex(grounding_material)
        span_id = f"span-{grounding_sha256[:12]}"

        if calibrated_confidence < min_confidence:
            filtered_count += 1
            continue

        grounded.append(
            GroundedCitationSpan(
                span_id=span_id,
                page=span.page,
                bbox=bbox,
                quote=span.quote,
                calibrated_confidence=calibrated_confidence,
                grounding_sha256=grounding_sha256,
                verified=False,
            )
        )

    return grounded, filtered_count
