"""SurrealDB repository and HMAC-SHA256 embed JWT adapter for R41-F23."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from typing import Any

from analytics.bi.r37_embedded_analytics_executive_dashboards_schema import (
    CANONICAL_ROUTE,
    CONTRACT_VERSION,
    FEATURE_ID,
    TABLE_NAME,
)
from api.auth_guard import get_validated_signing_secret
from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from open_notebook.exceptions import InvalidInputError

MIN_EMBED_TTL_SECONDS = 60
MAX_EMBED_TTL_SECONDS = 900


def _get_embed_signing_key() -> bytes:
    """Return validated HMAC-SHA256 signing key; fails closed on missing/default/weak keys."""
    return get_validated_signing_secret()


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode((segment + padding).encode("ascii"))


def mint_embed_jwt(
    tenant_id: str,
    dashboard_id: str,
    scopes: list[str],
    ttl_seconds: int,
) -> tuple[str, str, str]:
    """Mint a short-lived HMAC-SHA256 signed BI embed JWT.

    Returns `(token, jti, token_sha256)`. Never returns or exposes the signing key.
    """
    if ttl_seconds < MIN_EMBED_TTL_SECONDS or ttl_seconds > MAX_EMBED_TTL_SECONDS:
        raise InvalidInputError(
            f"Embed token TTL must be between {MIN_EMBED_TTL_SECONDS} and {MAX_EMBED_TTL_SECONDS} seconds."
        )
    if not tenant_id.strip():
        raise InvalidInputError("tenant_id is required to mint a BI embed token.")
    if not dashboard_id.strip():
        raise InvalidInputError("dashboard_id is required to mint a BI embed token.")

    signing_key = _get_embed_signing_key()
    now_ts = int(time.time())
    jti = f"jti-{uuid.uuid4().hex}"
    header = {"alg": "HS256", "typ": "JWT"}
    payload: dict[str, Any] = {
        "iss": CANONICAL_ROUTE,
        "sub": dashboard_id,
        "tid": tenant_id,
        "did": dashboard_id,
        "scopes": list(scopes),
        "jti": jti,
        "iat": now_ts,
        "exp": now_ts + ttl_seconds,
        "ver": CONTRACT_VERSION,
    }
    header_b64 = _b64url_encode(canonical_json(header).encode("utf-8"))
    payload_b64 = _b64url_encode(canonical_json(payload).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig_bytes = hmac.new(signing_key, signing_input, hashlib.sha256).digest()
    token = f"{header_b64}.{payload_b64}.{_b64url_encode(sig_bytes)}"
    return token, jti, sha256_hex(token)


def verify_embed_jwt(token: str, expected_tenant_id: str) -> dict[str, Any]:
    """Verify an HMAC-SHA256 signed BI embed JWT and enforce expiration and tenant binding."""
    parts = token.split(".")
    if len(parts) != 3:
        raise InvalidInputError("Malformed BI embed JWT.")

    header_b64, payload_b64, sig_b64 = parts
    signing_key = _get_embed_signing_key()
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = _b64url_encode(
        hmac.new(signing_key, signing_input, hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise InvalidInputError("Invalid BI embed JWT signature.")

    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise InvalidInputError("Invalid BI embed JWT encoding.") from exc

    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise InvalidInputError("Unsupported BI embed JWT signing algorithm.")
    if not isinstance(payload, dict):
        raise InvalidInputError("Invalid BI embed JWT claims.")

    exp = payload.get("exp")
    if not isinstance(exp, int) or exp < int(time.time()):
        raise InvalidInputError("BI embed JWT has expired.")
    if payload.get("tid") != expected_tenant_id:
        raise InvalidInputError("BI embed JWT tenant mismatch.")

    return payload


class EmbeddedAnalyticsRepository(SurrealStateRepository):
    """Live SurrealDB repository for `adv_notebook_report_schedules_f23`."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
