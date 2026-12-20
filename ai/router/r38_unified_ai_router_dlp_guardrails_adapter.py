"""SurrealDB repository, DLP guardrail scanner, and Pareto model selector for R41-F10."""

from __future__ import annotations

import re
from typing import Any, Optional

from ai.router.r38_unified_ai_router_dlp_guardrails_schema import (
    ENTITY_TABLE,
    FEATURE_ID,
    AiRouteCandidate,
    CandidateModelInput,
)
from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError

_DLP_COMBINED_RE = re.compile(
    "|".join(
        [
            r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
            r"\b\d{3}-\d{2}-\d{4}\b",
            r"(?:Bearer\s+[A-Za-z0-9_\-\.]{16,}|(?:sk|advnb)_[A-Za-z0-9_\-]{12,})",
            r"\b(?:\d{4}[-\s]?){3}\d{4}\b",
        ]
    )
)

_TYPED_DLP_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("AWS_ACCESS_KEY", "secret", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GITHUB_TOKEN", "secret", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("API_KEY", "secret", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("BEARER_TOKEN", "secret", re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{16,}")),
    ("SSN", "pii", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    (
        "EMAIL",
        "pii",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ),
    ("CREDIT_CARD", "pii", re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b")),
)


def _passes_luhn(raw: str) -> bool:
    digits = [int(ch) for ch in raw if ch.isdigit()]
    if len(digits) != 16:
        return False
    checksum = 0
    for idx, digit in enumerate(reversed(digits)):
        if idx % 2 == 1:
            doubled = digit * 2
            checksum += doubled - 9 if doubled > 9 else doubled
        else:
            checksum += digit
    return checksum % 10 == 0


def _mask_preview(value: str) -> str:
    if len(value) <= 4:
        return "****"
    return f"{value[:2]}***{value[-2:]}"


def scan_and_apply_dlp(prompt_text: str, dlp_mode: str) -> tuple[str, int, str]:
    """Scan prompt text for PII/secrets and apply configured DLP guardrail mode.

    Detects email addresses, US SSNs, bearer/API keys, and 16-digit card numbers.
    Returns `(output_prompt, findings_count, dlp_action_taken)`.
    """
    if dlp_mode not in ("redact", "block", "audit"):
        raise InvalidInputError(f"Unsupported DLP mode: '{dlp_mode}'.")

    sanitized, findings = _DLP_COMBINED_RE.subn("[REDACTED]", prompt_text)
    if findings > 0 and dlp_mode == "block":
        raise InvalidInputError(
            "DLP guardrail blocked prompt containing sensitive data."
        )
    if dlp_mode == "redact":
        return sanitized, findings, "redacted"
    return prompt_text, findings, "audited" if findings > 0 else "clean"


def select_pareto_model(
    candidates: list[CandidateModelInput],
    max_cost: float,
    max_latency: float,
) -> tuple[CandidateModelInput, float]:
    """Select the highest-utility candidate model within cost and latency bounds.

    Computes a deterministic Pareto utility score combining quality (0.5),
    normalized cost savings (0.25), and normalized latency savings (0.25),
    breaking exact score ties deterministically by `model_id`.
    """
    eligible = [
        candidate
        for candidate in candidates
        if candidate.cost_per_1k_usd <= max_cost
        and candidate.p95_latency_ms <= max_latency
    ]
    if not eligible:
        raise InvalidInputError(
            "No candidate model satisfies the configured max_cost and max_latency bounds."
        )

    scored: list[tuple[CandidateModelInput, float]] = []
    for candidate in eligible:
        score = round(
            candidate.quality_score * 0.5
            + (1.0 - candidate.cost_per_1k_usd / (max_cost + 1e-6)) * 0.25
            + (1.0 - candidate.p95_latency_ms / (max_latency + 1e-6)) * 0.25,
            4,
        )
        scored.append((candidate, score))

    scored.sort(key=lambda item: (-item[1], item[0].model_id))
    return scored[0]


def _dominates(a: AiRouteCandidate, b: AiRouteCandidate) -> bool:
    no_worse = (
        a.cost_per_1k_tokens <= b.cost_per_1k_tokens
        and a.latency_ms <= b.latency_ms
        and a.quality_score >= b.quality_score
    )
    strictly_better = (
        a.cost_per_1k_tokens < b.cost_per_1k_tokens
        or a.latency_ms < b.latency_ms
        or a.quality_score > b.quality_score
    )
    return no_worse and strictly_better


def scan_dlp_and_select_model(
    prompt_text: str,
    candidates: list[AiRouteCandidate],
    *,
    redact_pii: bool = True,
    block_on_secret: bool = True,
    max_latency_ms: Optional[float] = None,
    max_cost_per_1k: Optional[float] = None,
) -> dict[str, Any]:
    """Run typed regex DLP scanning and Pareto-frontier nondominated model selection."""
    findings: list[dict[str, str]] = []
    has_secret = False
    sanitized = prompt_text

    for finding_type, category, pattern in _TYPED_DLP_RULES:

        def _replace(
            match: re.Match[str],
            *,
            _type: str = finding_type,
            _category: str = category,
        ) -> str:
            nonlocal has_secret
            raw_value = match.group(0)
            if _type == "CREDIT_CARD" and not _passes_luhn(raw_value):
                return raw_value
            if _category == "secret":
                has_secret = True
            findings.append(
                {
                    "type": _type,
                    "category": _category,
                    "preview": _mask_preview(raw_value),
                }
            )
            if _category == "pii" and not redact_pii:
                return raw_value
            return f"[REDACTED:{_type}]"

        sanitized = pattern.sub(_replace, sanitized)

    blocked = has_secret and block_on_secret
    selected_model_id: Optional[str] = None
    pareto_frontier: list[str] = []

    if not blocked:
        eligible = [
            c
            for c in candidates
            if (max_latency_ms is None or c.latency_ms <= max_latency_ms)
            and (max_cost_per_1k is None or c.cost_per_1k_tokens <= max_cost_per_1k)
        ]
        if eligible:
            frontier = [
                cand
                for idx, cand in enumerate(eligible)
                if not any(
                    _dominates(other, cand)
                    for other_idx, other in enumerate(eligible)
                    if other_idx != idx
                )
            ]
            pareto_frontier = sorted(c.model_id for c in frontier)

            max_cost = max((c.cost_per_1k_tokens for c in frontier), default=0.0)
            min_cost = min((c.cost_per_1k_tokens for c in frontier), default=0.0)
            max_lat = max((c.latency_ms for c in frontier), default=0.0)
            min_lat = min((c.latency_ms for c in frontier), default=0.0)

            cost_span = max_cost - min_cost
            lat_span = max_lat - min_lat

            def _utility(cand: AiRouteCandidate) -> tuple[float, str]:
                cost_norm = (
                    1.0 - (cand.cost_per_1k_tokens - min_cost) / cost_span
                    if cost_span > 0.0
                    else 1.0
                )
                lat_norm = (
                    1.0 - (cand.latency_ms - min_lat) / lat_span
                    if lat_span > 0.0
                    else 1.0
                )
                score = cand.quality_score * 0.5 + cost_norm * 0.25 + lat_norm * 0.25
                return (-round(score, 6), cand.model_id)

            best = min(frontier, key=_utility)
            selected_model_id = best.model_id

    decision_sha256 = sha256_hex(
        canonical_json(
            {
                "blocked": blocked,
                "dlp_findings": findings,
                "sanitized_prompt_sha256": sha256_hex(sanitized),
                "selected_model_id": selected_model_id,
                "pareto_frontier": pareto_frontier,
            }
        )
    )

    return {
        "blocked": blocked,
        "dlp_findings": findings,
        "sanitized_prompt": sanitized,
        "selected_model_id": selected_model_id,
        "pareto_frontier": pareto_frontier,
        "decision_sha256": decision_sha256,
    }


class AiRouterRepository(SurrealStateRepository):
    """Live SurrealDB state repository for `adv_notebook_ai_routing_traces_f10`."""

    def __init__(self) -> None:
        super().__init__(table_name=ENTITY_TABLE, feature_id=FEATURE_ID)
