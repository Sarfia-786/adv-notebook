"""SurrealDB repository and Core Web Vitals helpers for R41-F38."""

from __future__ import annotations

import base64
import hashlib
from typing import Any

from apps.web_shell.standalone_web_application_schema import (
    FEATURE_ID,
    TABLE_NAME,
    BundleAssetEntry,
)
from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex


def compute_cwv_sla_met(*, lcp_ms: float, cls_score: float, inp_ms: float) -> bool:
    """Evaluate Core Web Vitals SLA thresholds for standalone web shell sessions."""
    return lcp_ms < 1200.0 and cls_score < 0.05 and inp_ms < 100.0


def compute_session_digest(
    *,
    tenant_id: str,
    user_id: str,
    active_route: str,
    theme_token: str,
    standalone_mode: bool,
    prefs: dict[str, str],
) -> str:
    """Compute a deterministic SHA-256 digest of the session bootstrap state."""
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "active_route": active_route,
                "theme_token": theme_token,
                "standalone_mode": standalone_mode,
                "prefs": prefs,
            }
        )
    )


def verify_web_shell_manifest(
    *,
    run_id: str,
    tenant_id: str,
    assets: list[BundleAssetEntry],
    connect_src: list[str],
    script_nonce: str,
) -> dict[str, Any]:
    """Compute SRI sha384 digests for bundle assets and build a strict CSP header."""
    asset_sri_map: dict[str, str] = {}
    mismatched_assets: list[str] = []

    for asset in assets:
        raw_digest = hashlib.sha384(asset.content.encode("utf-8")).digest()
        sri = f"sha384-{base64.b64encode(raw_digest).decode('ascii')}"
        asset_sri_map[asset.path] = sri
        if asset.expected_sri_sha384 is not None and asset.expected_sri_sha384 != sri:
            mismatched_assets.append(asset.path)

    verified: bool = len(mismatched_assets) == 0
    connect_directive = " ".join(connect_src) if connect_src else "'self'"
    csp_header = (
        f"default-src 'self'; "
        f"script-src 'self' 'nonce-{script_nonce}'; "
        f"style-src 'self'; "
        f"object-src 'none'; "
        f"frame-ancestors 'none'; "
        f"connect-src {connect_directive}"
    )
    manifest_sha256 = sha256_hex(
        canonical_json(
            {
                "run_id": run_id,
                "tenant_id": tenant_id,
                "verified": verified,
                "csp_header": csp_header,
                "asset_sri_map": asset_sri_map,
                "mismatched_assets": mismatched_assets,
            }
        )
    )
    return {
        "run_id": run_id,
        "tenant_id": tenant_id,
        "verified": verified,
        "csp_header": csp_header,
        "asset_sri_map": asset_sri_map,
        "mismatched_assets": mismatched_assets,
        "manifest_sha256": manifest_sha256,
    }


class StandaloneWebAppRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F38 standalone web workspace sessions."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
