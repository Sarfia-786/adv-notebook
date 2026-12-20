"""SurrealDB repository and expiring HMAC signed media proxy token generator for R41-F46."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from api.auth_guard import get_validated_signing_secret
from core.prod_kernel import SurrealStateRepository, canonical_json
from open_notebook.exceptions import InvalidInputError
from research.media_timestamps.video_audio_source_timestamp_citations_schema import (
    FEATURE_ID,
    TABLE_NAME,
)


def validate_timestamp_span(
    *, start_ms: int, end_ms: int, media_duration_ms: int
) -> None:
    if start_ms >= end_ms:
        raise InvalidInputError("start_ms must be strictly less than end_ms.")
    if end_ms > media_duration_ms:
        raise InvalidInputError("end_ms cannot exceed media_duration_ms.")


def _b64u_enc(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_dec(segment: str) -> bytes:
    pad = "=" * ((4 - len(segment) % 4) % 4)
    return base64.urlsafe_b64decode(segment + pad)


def sign_media_proxy_token(
    *,
    tenant_id: str,
    media_id: str,
    start_ms: int,
    end_ms: int,
    ttl_seconds: int = 900,
) -> str:
    """Issue a signed expiring media proxy token (`mp1.<b64payload>.<hexsig>`) with nonce & exp."""
    secret = get_validated_signing_secret()
    now = int(time.time())
    payload = {
        "tenant_id": tenant_id,
        "media_id": media_id,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "nonce": secrets.token_hex(8),
        "iat": now,
        "exp": now + max(1, ttl_seconds),
    }
    encoded = _b64u_enc(canonical_json(payload).encode("utf-8"))
    sig = hmac.new(secret, f"mp1.{encoded}".encode("ascii"), hashlib.sha256).hexdigest()
    return f"mp1.{encoded}.{sig}"


def verify_media_proxy_token(token: str) -> dict[str, Any]:
    """Verify an expiring media proxy token's HMAC signature and TTL."""
    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != "mp1":
        raise InvalidInputError("Malformed media proxy token.")
    _, encoded, provided_sig = parts
    secret = get_validated_signing_secret()
    expected_sig = hmac.new(
        secret, f"mp1.{encoded}".encode("ascii"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise InvalidInputError("Invalid media proxy token signature.")
    try:
        claims = json.loads(_b64u_dec(encoded).decode("utf-8"))
    except Exception as exc:
        raise InvalidInputError("Corrupt media proxy token payload.") from exc
    if not isinstance(claims, dict) or int(claims.get("exp", 0)) < int(time.time()):
        raise InvalidInputError("Media proxy token has expired.")
    return claims


class MediaTimestampRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F46 video/audio timestamp citations."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)
