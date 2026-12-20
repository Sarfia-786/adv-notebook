"""SurrealDB repository and sovereign air-gap policy audit engine for R41-F68."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

from core.prod_kernel import SurrealStateRepository, sha256_hex
from research.sovereign_local_mode.sovereign_local_mode_schema import (
    FEATURE_ID,
    TABLE_NAME,
)

APPROVED_OPEN_WEIGHT_LICENSES = frozenset(
    {"apache-2.0", "mit", "bsd-3-clause", "bsd-2-clause"}
)
QUARANTINED_LICENSES = frozenset({"cc-by-nc", "openrail-m", "proprietary"})
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_LOCAL_SUFFIXES = (".internal", ".local")
_GRAPHRAG_CONTEXT_THRESHOLD = 65536


def _extract_hostname(endpoint: str) -> str:
    raw = endpoint.strip()
    if not raw:
        return ""
    candidate = raw if "://" in raw else f"http://{raw}"
    parsed = urlparse(candidate)
    return (parsed.hostname or "").strip().lower()


def _is_local_hostname(hostname: str) -> bool:
    if not hostname:
        return False
    if hostname in _LOCAL_HOSTS:
        return True
    return any(hostname.endswith(suffix) for suffix in _LOCAL_SUFFIXES)


def audit_sovereign_airgap_policy(
    *,
    run_id: str,
    tenant_id: str,
    model_name: str,
    weight_license: str,
    configured_endpoints: list[str],
    context_tokens: int,
) -> dict[str, Any]:
    """Audit open-weight license safety, egress isolation, and GraphRAG chunking needs."""
    normalized_license = weight_license.strip().lower()
    license_quarantined = normalized_license in QUARANTINED_LICENSES or any(
        trap in normalized_license for trap in QUARANTINED_LICENSES
    )
    license_approved = (
        not license_quarantined and normalized_license in APPROVED_OPEN_WEIGHT_LICENSES
    )

    blocked_egress_endpoints: list[str] = []
    allowed_local_endpoints: list[str] = []
    for endpoint in configured_endpoints:
        hostname = _extract_hostname(endpoint)
        if _is_local_hostname(hostname):
            allowed_local_endpoints.append(endpoint)
        else:
            blocked_egress_endpoints.append(endpoint)

    airgap_compliant = len(blocked_egress_endpoints) == 0
    graphrag_chunking_required = context_tokens < _GRAPHRAG_CONTEXT_THRESHOLD

    canonical_payload = {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "model_name": model_name,
        "weight_license": weight_license,
        "license_approved": license_approved,
        "license_quarantined": license_quarantined,
        "airgap_compliant": airgap_compliant,
        "blocked_egress_endpoints": blocked_egress_endpoints,
        "allowed_local_endpoints": allowed_local_endpoints,
        "context_tokens": context_tokens,
        "graphrag_chunking_required": graphrag_chunking_required,
    }
    policy_sha256 = sha256_hex(json.dumps(canonical_payload, sort_keys=True))
    canonical_payload["policy_sha256"] = policy_sha256
    return canonical_payload


class SovereignLocalModeRepository(SurrealStateRepository):
    """Live async SurrealDB repository for R41-F68."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
