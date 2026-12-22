"""SurrealDB repository and i18n/RTL/gzip bundle helpers for R41-F33."""

from __future__ import annotations

import gzip
import re
from typing import Any

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError
from ux.i18n.full_i18n_rtl_regional_compliance_pack_schema import (
    FEATURE_ID,
    TABLE_NAME,
    TextDirection,
)

RTL_PREFIXES: tuple[str, ...] = ("ar", "he", "fa", "ur")
GZIP_SIZE_SLA_BYTES: int = 15360

_ICU_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*(?:\s*,[^}]*)?\}")
_SIMPLE_VAR_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")

FALLBACK_CATALOGS: dict[str, dict[str, str]] = {
    "en-US": {
        "greeting": "Hello {name}",
        "export_cta": "Export",
        "privacy_notice": "Your data is processed in accordance with applicable privacy laws.",
        "consent_label": "I accept the data processing terms.",
    }
}

REQUIRED_COMPLIANCE_KEYS: dict[str, tuple[str, ...]] = {
    "gdpr": ("privacy_notice", "consent_label"),
    "ccpa": ("privacy_notice", "consent_label"),
    "dpdp": ("privacy_notice", "consent_label"),
    "pipl": ("privacy_notice", "consent_label"),
    "global": (),
}


def detect_text_direction(locale: str) -> TextDirection:
    """Return 'rtl' for Arabic, Hebrew, Persian, and Urdu locale prefixes, else 'ltr'."""
    base = locale.strip().lower().split("-", 1)[0].split("_", 1)[0]
    if base in RTL_PREFIXES:
        return "rtl"
    return "ltr"


def validate_icu_balanced_braces(key: str, template: str) -> None:
    """Reject unbalanced '{' or '}' braces in an ICU message template."""
    depth = 0
    for ch in template:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                raise InvalidInputError(
                    f"ICU message '{key}' contains an unmatched closing brace '}}'."
                )
    if depth != 0:
        raise InvalidInputError(
            f"ICU message '{key}' contains an unmatched opening brace '{{'."
        )


def validate_icu_messages(messages: dict[str, str]) -> None:
    """Validate balanced ICU braces across every message entry."""
    for key, value in messages.items():
        validate_icu_balanced_braces(key, value)


def interpolate_icu_message(template: str, variables: dict[str, Any]) -> str:
    """Validate balanced braces and interpolate simple ``{var}`` placeholders."""
    validate_icu_balanced_braces("runtime", template)

    def _replace(match: re.Match[str]) -> str:
        var_name = match.group(1)
        if var_name in variables:
            return str(variables[var_name])
        return match.group(0)

    return _SIMPLE_VAR_RE.sub(_replace, template)


def verify_compliance_keys(
    compliance_regime: str, messages: dict[str, str]
) -> list[str]:
    """Return warnings for any compliance-regime required keys missing from the catalog."""
    required = REQUIRED_COMPLIANCE_KEYS.get(compliance_regime.strip().lower(), ())
    warnings: list[str] = []
    for key in required:
        if key not in messages or not messages[key].strip():
            warnings.append(
                f"Missing required '{compliance_regime}' compliance key: '{key}'."
            )
    return warnings


def count_icu_placeholders(messages: dict[str, str]) -> int:
    """Count ICU-style placeholder tokens across all message values."""
    total = 0
    for value in messages.values():
        total += len(_ICU_PLACEHOLDER_RE.findall(value))
    return total


def measure_bundle(
    *,
    locale: str,
    fallback_locale: str,
    compliance_regime: str,
    messages: dict[str, str],
) -> tuple[TextDirection, int, int, int, bool, str, list[str]]:
    """Validate ICU syntax, merge fallback locale, and compute bundle metrics."""
    validate_icu_messages(messages)
    compliance_warnings = verify_compliance_keys(compliance_regime, messages)
    fallback_catalog = FALLBACK_CATALOGS.get(fallback_locale, {})
    merged_messages = {**fallback_catalog, **messages}

    canonical = canonical_json(
        {
            "locale": locale,
            "fallback_locale": fallback_locale,
            "compliance_regime": compliance_regime,
            "messages": merged_messages,
        }
    )
    raw_bytes = canonical.encode("utf-8")
    gzip_bytes = len(gzip.compress(raw_bytes, compresslevel=6))
    size_sla_met = gzip_bytes <= GZIP_SIZE_SLA_BYTES
    bundle_sha256 = sha256_hex(canonical)
    text_direction = detect_text_direction(locale)
    message_count = len(merged_messages)
    icu_placeholder_count = count_icu_placeholders(merged_messages)
    return (
        text_direction,
        message_count,
        icu_placeholder_count,
        gzip_bytes,
        size_sla_met,
        bundle_sha256,
        compliance_warnings,
    )


class I18nComplianceRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F33 i18n, RTL & regional compliance bundles."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
