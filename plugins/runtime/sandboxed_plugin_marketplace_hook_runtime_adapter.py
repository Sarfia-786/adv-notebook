"""SurrealDB repository, capability-manifest sandbox validator, and hook executor for R41-F32."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import time

from core.prod_kernel import SurrealStateRepository, canonical_json
from open_notebook.exceptions import InvalidInputError
from plugins.runtime.sandboxed_plugin_marketplace_hook_runtime_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

ALLOWED_SANDBOX_CAPABILITIES = frozenset(
    {
        "read:notebook",
        "read:sources",
        "read:citations",
        "write:annotations",
        "emit:event",
        "ui:panel",
    }
)

_HOOK_REQUIRED_CAPABILITIES: dict[str, str] = {
    "transform_markdown": "write:annotations",
    "extract_citations": "read:citations",
    "redact_pii": "read:notebook",
    "echo": "emit:event",
}

_MAX_HOOK_INPUT_CHARS = 65536
_CITATION_RE = re.compile(r"\[[^\]]{1,120}\]")
_EMAIL_PII_RE = re.compile(r"\b[^@\s]+@[^@\s]+\.[^@\s]+\b")
_NUMBER_PII_RE = re.compile(r"\b\d{10,}\b")


def validate_sandbox_capabilities(capabilities: list[str]) -> list[str]:
    """Fail-closed capability-manifest sandbox check rejecting any unapproved host capability."""
    cleaned = sorted({c.strip().lower() for c in capabilities if c.strip()})
    if not cleaned:
        raise InvalidInputError("At least one sandbox capability is required.")
    disallowed = [c for c in cleaned if c not in ALLOWED_SANDBOX_CAPABILITIES]
    if disallowed:
        raise InvalidInputError(
            f"Sandbox policy rejected disallowed plugin capabilities: {', '.join(disallowed)}."
        )
    return cleaned


def execute_sandboxed_hook(
    hook_name: str,
    capabilities: list[str],
    hook_input: str,
) -> tuple[str, float]:
    """Execute a bounded deterministic built-in hook transform under strict capability checks.

    Returns ``(transformed_output, cold_start_ms)`` measured with ``time.perf_counter()``.
    """
    t0 = time.perf_counter()
    granted = set(validate_sandbox_capabilities(capabilities))
    normalized_hook = hook_name.strip().lower()
    if normalized_hook not in _HOOK_REQUIRED_CAPABILITIES:
        raise InvalidInputError(
            f"Unsupported sandbox hook '{hook_name}'. Allowed: {sorted(_HOOK_REQUIRED_CAPABILITIES)}."
        )
    required_cap = _HOOK_REQUIRED_CAPABILITIES[normalized_hook]
    if required_cap not in granted:
        raise InvalidInputError(
            f"Sandbox hook '{normalized_hook}' requires capability '{required_cap}'."
        )
    bounded = hook_input[:_MAX_HOOK_INPUT_CHARS]

    if normalized_hook == "transform_markdown":
        lines = [line.rstrip() for line in bounded.replace("\r\n", "\n").split("\n")]
        output = "\n".join(lines).strip()
    elif normalized_hook == "extract_citations":
        matches = sorted(set(_CITATION_RE.findall(bounded)))
        output = ", ".join(matches)
    elif normalized_hook == "redact_pii":
        redacted = _EMAIL_PII_RE.sub("[REDACTED_EMAIL]", bounded)
        output = _NUMBER_PII_RE.sub("[REDACTED_NUMBER]", redacted)
    else:  # echo
        output = bounded.strip()

    cold_start_ms = round((time.perf_counter() - t0) * 1000.0, 4)
    return output, cold_start_ms


def sign_plugin_manifest(
    *,
    tenant_id: str,
    plugin_id: str,
    plugin_version: str,
    hook_event: str,
    capabilities: list[str],
) -> str:
    secret = os.getenv("OPEN_NOTEBOOK_ENCRYPTION_KEY", "").strip()
    if not secret:
        raise InvalidInputError(
            "OPEN_NOTEBOOK_ENCRYPTION_KEY is required for plugin manifest signing."
        )
    body = canonical_json(
        {
            "tenant_id": tenant_id,
            "plugin_id": plugin_id,
            "plugin_version": plugin_version,
            "hook_event": hook_event,
            "capabilities": capabilities,
        }
    )
    return hmac.new(
        secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256
    ).hexdigest()


class PluginRuntimeRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F32 sandboxed plugin extensions."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
