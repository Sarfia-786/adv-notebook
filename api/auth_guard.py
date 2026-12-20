"""Centralized fail-closed server-side Auth, Tenant Isolation, ReBAC & RBAC Guard.

Enforces production authentication and authorization for all `/api/v2/adv_notebook/*`
routes without ever trusting spoofable raw identity/role headers:

- Extracts credentials strictly from:
  1. `X-API-Key: <plaintext_key>` -> SHA-256 lookup against SurrealDB `prod_api_key`
     with revocation AND `expires_at` enforcement
  2. `Authorization: Bearer <signed_token>` -> HMAC-SHA256 verified token signed
     with validated `OPEN_NOTEBOOK_ENCRYPTION_KEY` (with seamless dual-key rotation via
     `OPEN_NOTEBOOK_ENCRYPTION_KEY_PREVIOUS`), `jti` revocation check, and SurrealDB
     `prod_tenant_membership` verification
  3. `Cookie: adv_notebook_session=<signed_token>` -> same HMAC-SHA256 verification
- NEVER trusts raw `x-tenant-id`, `x-actor-id`, `x-actor-roles`, or
  `x-actor-permissions` headers as authentication or authorization inputs.
- Populates deterministic `zed_token` on `ProdAuthContext` and provides
  `evaluate_rebac_access()` for resource-level principal & scope checks.
- Returns structured JSON error responses with `Cache-Control: no-store`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine, Optional, Sequence

from fastapi import Request
from fastapi.responses import JSONResponse

from open_notebook.database.repository import repo_query
from open_notebook.utils.encryption import DEFAULT_ENCRYPTION_KEY, get_secret_from_env

SESSION_COOKIE_NAME = "adv_notebook_session"
VALID_ROLES = frozenset({"viewer", "editor", "admin"})
ROLE_RANK: dict[str, int] = {"viewer": 1, "editor": 2, "admin": 3}
NO_STORE_HEADERS: dict[str, str] = {"Cache-Control": "no-store"}

_REVOKED_JTIS: set[str] = set()


def revoke_session_jti(jti: str) -> None:
    """Revoke a signed session token by its `jti` claim."""
    cleaned = jti.strip()
    if cleaned:
        _REVOKED_JTIS.add(cleaned)


def is_jti_revoked(jti: Optional[str]) -> bool:
    return bool(jti and jti in _REVOKED_JTIS)


def clear_revoked_jtis() -> None:
    _REVOKED_JTIS.clear()


class ProdAuthError(Exception):
    """Fail-closed authentication/authorization error rendered with no-store headers."""

    def __init__(self, status_code: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail

    def to_response(self) -> JSONResponse:
        return JSONResponse(
            status_code=self.status_code,
            content={"code": self.code, "detail": self.detail},
            headers=dict(NO_STORE_HEADERS),
        )


@dataclass(frozen=True)
class ProdAuthContext:
    """Verified server-side principal & tenant context."""

    tenant_id: str
    actor_id: str
    roles: tuple[str, ...]
    auth_method: str
    key_id: Optional[str] = None
    e2ee_key_id: Optional[str] = None
    zed_token: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def has_any_role(self, allowed_roles: Sequence[str]) -> bool:
        if not self.roles:
            return False
        allowed_set = {r.lower() for r in allowed_roles}
        return any(r.lower() in allowed_set for r in self.roles)

    def derived_scopes(self) -> set[str]:
        scopes = {
            f"tenant:{self.tenant_id}",
            f"actor:{self.actor_id}",
        }
        for role in self.roles:
            scopes.add(f"role:{role}")
        if "admin" in self.roles:
            scopes.add("scope:admin")
        return scopes


def compute_zed_token(tenant_id: str, actor_id: str, roles: Sequence[str]) -> str:
    """Compute a deterministic ReBAC consistency token for the verified principal."""
    material = f"{tenant_id}|{actor_id}|{','.join(sorted(roles))}"
    return f"zt_{hashlib.sha256(material.encode('utf-8')).hexdigest()[:24]}"


def get_validated_signing_secret() -> bytes:
    """Return validated HMAC signing secret from env; fail closed if missing/default."""
    secret = get_secret_from_env("OPEN_NOTEBOOK_ENCRYPTION_KEY")
    if not secret or not secret.strip():
        raise ProdAuthError(
            status_code=401,
            code="UNAUTHENTICATED",
            detail="Server signing key is not configured.",
        )
    if secret.strip() == DEFAULT_ENCRYPTION_KEY:
        raise ProdAuthError(
            status_code=401,
            code="UNAUTHENTICATED",
            detail="Server signing key must not use the public default placeholder.",
        )
    if len(secret.strip()) < 16:
        raise ProdAuthError(
            status_code=401,
            code="UNAUTHENTICATED",
            detail="Server signing key does not meet minimum entropy length.",
        )
    return hashlib.sha256(secret.strip().encode("utf-8")).digest()


def _get_previous_signing_secret() -> Optional[bytes]:
    """Optional previous signing key for zero-downtime key rotation."""
    prev = get_secret_from_env("OPEN_NOTEBOOK_ENCRYPTION_KEY_PREVIOUS")
    if not prev or not prev.strip():
        return None
    cleaned = prev.strip()
    if cleaned == DEFAULT_ENCRYPTION_KEY or len(cleaned) < 16:
        return None
    return hashlib.sha256(cleaned.encode("utf-8")).digest()


def hash_api_key(raw_api_key: str) -> str:
    """Compute SHA-256 hex digest used to index/lookup `prod_api_key.lookup_hash`."""
    return hashlib.sha256(raw_api_key.encode("utf-8")).hexdigest()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * ((4 - len(segment) % 4) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def _is_expired_timestamp(raw_expires: Any) -> bool:
    if raw_expires is None:
        return False
    now_ts = time.time()
    if isinstance(raw_expires, (int, float)):
        return float(raw_expires) <= now_ts
    if isinstance(raw_expires, str) and raw_expires.strip():
        try:
            dt = datetime.fromisoformat(raw_expires.strip().replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp() <= now_ts
        except ValueError:
            return True
    return False


def issue_signed_session_token(
    *,
    tenant_id: str,
    actor_id: str,
    roles: Sequence[str],
    ttl_seconds: int = 3600,
    e2ee_key_id: Optional[str] = None,
    jti: Optional[str] = None,
    signing_secret: Optional[bytes] = None,
) -> str:
    """Issue an HMAC-SHA256 signed token (`v1.<b64payload>.<b64sig>`) with `jti`."""
    key = (
        signing_secret if signing_secret is not None else get_validated_signing_secret()
    )
    now = int(time.time())
    payload = {
        "v": 1,
        "jti": jti or f"jti_{uuid.uuid4().hex[:16]}",
        "tid": tenant_id,
        "sub": actor_id,
        "roles": [r.lower() for r in roles],
        "iat": now,
        "exp": now + max(1, ttl_seconds),
    }
    if e2ee_key_id:
        payload["e2ee_key_id"] = e2ee_key_id
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    payload_b64 = _b64url_encode(payload_bytes)
    signing_input = f"v1.{payload_b64}".encode("ascii")
    sig = hmac.new(key, signing_input, hashlib.sha256).digest()
    return f"v1.{payload_b64}.{_b64url_encode(sig)}"


def verify_signed_session_token(
    token: str,
    *,
    signing_secret: Optional[bytes] = None,
) -> dict[str, Any]:
    """Verify HMAC-SHA256 signature (supporting dual-key rotation), expiry, and `jti`."""
    primary_key = (
        signing_secret if signing_secret is not None else get_validated_signing_secret()
    )
    candidate_keys = [primary_key]
    if signing_secret is None:
        prev_key = _get_previous_signing_secret()
        if prev_key is not None:
            candidate_keys.append(prev_key)

    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != "v1":
        raise ProdAuthError(
            401, "UNAUTHENTICATED", "Malformed bearer or session token."
        )
    _, payload_b64, sig_b64 = parts
    try:
        provided_sig = _b64url_decode(sig_b64)
        payload_bytes = _b64url_decode(payload_b64)
    except Exception as exc:
        raise ProdAuthError(401, "UNAUTHENTICATED", "Invalid token encoding.") from exc

    signing_input = f"v1.{payload_b64}".encode("ascii")
    verified = any(
        hmac.compare_digest(
            provided_sig, hmac.new(key, signing_input, hashlib.sha256).digest()
        )
        for key in candidate_keys
    )
    if not verified:
        raise ProdAuthError(401, "UNAUTHENTICATED", "Invalid token signature.")

    try:
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:
        raise ProdAuthError(401, "UNAUTHENTICATED", "Invalid token payload.") from exc

    if not isinstance(payload, dict):
        raise ProdAuthError(401, "UNAUTHENTICATED", "Invalid token claims.")
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or int(exp) < int(time.time()):
        raise ProdAuthError(401, "UNAUTHENTICATED", "Token has expired.")
    if is_jti_revoked(payload.get("jti")):
        raise ProdAuthError(401, "UNAUTHENTICATED", "Token has been revoked.")
    if not payload.get("tid") or not payload.get("sub"):
        raise ProdAuthError(401, "UNAUTHENTICATED", "Token missing required claims.")
    return payload


ApiKeyLookupFn = Callable[[str], Coroutine[Any, Any, Optional[dict[str, Any]]]]
MembershipLookupFn = Callable[[str, str], Coroutine[Any, Any, Optional[dict[str, Any]]]]


async def default_api_key_lookup(lookup_hash: str) -> Optional[dict[str, Any]]:
    """Query SurrealDB `prod_api_key` by SHA-256 `lookup_hash`."""
    rows = await repo_query(
        "SELECT * FROM prod_api_key "
        "WHERE lookup_hash = $lookup_hash AND revoked = false LIMIT 1",
        {"lookup_hash": lookup_hash},
    )
    if not rows:
        return None
    row = rows[0]
    if isinstance(row, dict) and "result" in row and isinstance(row["result"], list):
        return row["result"][0] if row["result"] else None
    return row if isinstance(row, dict) else None


async def default_membership_lookup(
    tenant_id: str, actor_id: str
) -> Optional[dict[str, Any]]:
    """Query SurrealDB `prod_tenant_membership` for `(tenant_id, actor_id)`."""
    rows = await repo_query(
        "SELECT * FROM prod_tenant_membership "
        "WHERE tenant_id = $tenant_id AND actor_id = $actor_id "
        "AND active = true LIMIT 1",
        {"tenant_id": tenant_id, "actor_id": actor_id},
    )
    if not rows:
        return None
    row = rows[0]
    if isinstance(row, dict) and "result" in row and isinstance(row["result"], list):
        return row["result"][0] if row["result"] else None
    return row if isinstance(row, dict) else None


def _normalize_roles(raw_roles: Any) -> tuple[str, ...]:
    if not isinstance(raw_roles, (list, tuple, set)):
        return ()
    cleaned: list[str] = []
    for item in raw_roles:
        if isinstance(item, str):
            val = item.strip().lower()
            if val in VALID_ROLES and val not in cleaned:
                cleaned.append(val)
    return tuple(cleaned)


async def verify_prod_auth(
    request: Request,
    *,
    required_roles: Sequence[str] = ("viewer", "editor", "admin"),
    expected_tenant_id: Optional[str] = None,
    api_key_lookup: ApiKeyLookupFn = default_api_key_lookup,
    membership_lookup: MembershipLookupFn = default_membership_lookup,
    signing_secret: Optional[bytes] = None,
) -> ProdAuthContext:
    """Authenticate and authorize a request fail-closed.

    Never reads identity or roles from raw `x-actor-id`, `x-actor-roles`, or
    `x-actor-permissions` headers. Validates optional `x-tenant-id` header strictly
    as a mismatch check against the verified credential's `tenant_id`.
    """
    raw_api_key = request.headers.get("X-API-Key")
    auth_header = request.headers.get("Authorization")
    session_cookie = request.cookies.get(SESSION_COOKIE_NAME)

    ctx: Optional[ProdAuthContext] = None

    if raw_api_key and raw_api_key.strip():
        lookup_hash = hash_api_key(raw_api_key.strip())
        try:
            record = await api_key_lookup(lookup_hash)
        except ProdAuthError:
            raise
        except Exception as exc:
            raise ProdAuthError(
                401, "UNAUTHENTICATED", "API key verification failed."
            ) from exc
        if not record or record.get("revoked") is True:
            raise ProdAuthError(401, "UNAUTHENTICATED", "Invalid or revoked API key.")
        if _is_expired_timestamp(record.get("expires_at")):
            raise ProdAuthError(401, "UNAUTHENTICATED", "API key has expired.")
        tenant_id = str(record.get("tenant_id") or "").strip()
        actor_id = str(record.get("actor_id") or "").strip()
        if not tenant_id or not actor_id:
            raise ProdAuthError(401, "UNAUTHENTICATED", "Incomplete API key record.")
        roles = _normalize_roles(record.get("roles"))
        ctx = ProdAuthContext(
            tenant_id=tenant_id,
            actor_id=actor_id,
            roles=roles,
            auth_method="api_key",
            key_id=str(record.get("id") or lookup_hash[:12]),
            e2ee_key_id=record.get("e2ee_key_id"),
            zed_token=compute_zed_token(tenant_id, actor_id, roles),
        )
    elif auth_header and auth_header.strip():
        parts = auth_header.strip().split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            raise ProdAuthError(
                401, "UNAUTHENTICATED", "Invalid Authorization header format."
            )
        claims = verify_signed_session_token(
            parts[1].strip(), signing_secret=signing_secret
        )
        tenant_id = str(claims["tid"]).strip()
        actor_id = str(claims["sub"]).strip()
        try:
            membership = await membership_lookup(tenant_id, actor_id)
        except ProdAuthError:
            raise
        except Exception as exc:
            raise ProdAuthError(
                401, "UNAUTHENTICATED", "Membership verification failed."
            ) from exc
        if not membership or membership.get("active") is False:
            raise ProdAuthError(
                403, "FORBIDDEN_ROLE", "No active tenant membership for principal."
            )
        db_roles = _normalize_roles(membership.get("roles"))
        ctx = ProdAuthContext(
            tenant_id=tenant_id,
            actor_id=actor_id,
            roles=db_roles,
            auth_method="bearer_token",
            e2ee_key_id=claims.get("e2ee_key_id"),
            zed_token=compute_zed_token(tenant_id, actor_id, db_roles),
        )
    elif session_cookie and session_cookie.strip():
        claims = verify_signed_session_token(
            session_cookie.strip(), signing_secret=signing_secret
        )
        tenant_id = str(claims["tid"]).strip()
        actor_id = str(claims["sub"]).strip()
        try:
            membership = await membership_lookup(tenant_id, actor_id)
        except ProdAuthError:
            raise
        except Exception as exc:
            raise ProdAuthError(
                401, "UNAUTHENTICATED", "Session membership verification failed."
            ) from exc
        if not membership or membership.get("active") is False:
            raise ProdAuthError(
                403, "FORBIDDEN_ROLE", "No active tenant membership for session."
            )
        db_roles = _normalize_roles(membership.get("roles"))
        ctx = ProdAuthContext(
            tenant_id=tenant_id,
            actor_id=actor_id,
            roles=db_roles,
            auth_method="session_cookie",
            e2ee_key_id=claims.get("e2ee_key_id"),
            zed_token=compute_zed_token(tenant_id, actor_id, db_roles),
        )
    else:
        raise ProdAuthError(
            401,
            "UNAUTHENTICATED",
            "Missing verified credentials (X-API-Key, Bearer token, or session cookie).",
        )

    # Cross-check optional tenant header strictly for mismatch (never trust as source of identity)
    declared_tenant = request.headers.get("X-Tenant-Id")
    if declared_tenant is not None and declared_tenant.strip() != ctx.tenant_id:
        raise ProdAuthError(
            403,
            "TENANT_HEADER_MISMATCH",
            "Declared tenant header does not match authenticated tenant.",
        )

    if expected_tenant_id is not None and expected_tenant_id.strip() != ctx.tenant_id:
        raise ProdAuthError(
            403,
            "TENANT_MISMATCH",
            "Authenticated principal cannot access another tenant's resource.",
        )

    if not ctx.roles or not ctx.has_any_role(required_roles):
        raise ProdAuthError(
            403,
            "FORBIDDEN_ROLE",
            f"Principal lacks required role(s): {', '.join(required_roles)}.",
        )

    return ctx


def assert_tenant_resource_access(
    ctx: ProdAuthContext, resource_tenant_id: str
) -> None:
    """Fail closed with 403 TENANT_MISMATCH when a resource belongs to another tenant."""
    if resource_tenant_id != ctx.tenant_id:
        raise ProdAuthError(
            403,
            "TENANT_MISMATCH",
            "Cross-tenant resource access is forbidden.",
        )


def evaluate_rebac_access(
    ctx: ProdAuthContext,
    *,
    resource_id: str,
    allowed_principals: Sequence[str] = (),
    required_scopes: Sequence[str] = (),
    granted_scopes: Optional[Sequence[str]] = None,
) -> dict[str, Any]:
    """Fail-closed resource-level ReBAC check returning an auditable decision."""
    if "admin" in ctx.roles:
        return {
            "allowed": True,
            "resource_id": resource_id,
            "actor_id": ctx.actor_id,
            "zed_token": ctx.zed_token,
            "reason": "admin_role",
        }
    if allowed_principals:
        allowed_set = {p.strip() for p in allowed_principals if p and p.strip()}
        if (
            ctx.actor_id not in allowed_set
            and f"tenant:{ctx.tenant_id}" not in allowed_set
        ):
            raise ProdAuthError(
                403,
                "REBAC_DENIED",
                f"Principal '{ctx.actor_id}' is not authorized for resource '{resource_id}'.",
            )
    if required_scopes:
        effective_scopes = set(ctx.derived_scopes())
        if granted_scopes:
            effective_scopes.update(granted_scopes)
        missing = sorted(set(required_scopes) - effective_scopes)
        if missing:
            raise ProdAuthError(
                403,
                "REBAC_SCOPE_DENIED",
                f"Principal lacks required ReBAC scope(s): {', '.join(missing)}.",
            )
    return {
        "allowed": True,
        "resource_id": resource_id,
        "actor_id": ctx.actor_id,
        "zed_token": ctx.zed_token,
        "reason": "principal_and_scope_matched",
    }


def require_prod_auth(
    required_roles: Sequence[str] = ("viewer", "editor", "admin"),
) -> Callable[[Request], Coroutine[Any, Any, ProdAuthContext]]:
    """FastAPI dependency factory enforcing centralized fail-closed auth & RBAC."""

    async def _dependency(request: Request) -> ProdAuthContext:
        return await verify_prod_auth(request, required_roles=required_roles)

    return _dependency
