"""Positive and negative regression tests for centralized fail-closed api/auth_guard.py."""

from __future__ import annotations

import hashlib
import time

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient

from api.auth_guard import (
    SESSION_COOKIE_NAME,
    ProdAuthContext,
    ProdAuthError,
    assert_tenant_resource_access,
    get_validated_signing_secret,
    hash_api_key,
    issue_signed_session_token,
    verify_prod_auth,
    verify_signed_session_token,
)

TEST_SECRET_RAW = "prod-test-signing-key-with-high-entropy-99887766"
TEST_SECRET = hashlib.sha256(TEST_SECRET_RAW.encode("utf-8")).digest()


def _build_test_app(
    *,
    api_keys: dict[str, dict[str, object]],
    memberships: dict[tuple[str, str], dict[str, object]],
) -> FastAPI:
    app = FastAPI()

    @app.exception_handler(ProdAuthError)
    async def _handle_prod_auth_error(_request, exc: ProdAuthError):
        return exc.to_response()

    async def _api_key_lookup(lookup_hash: str):
        return api_keys.get(lookup_hash)

    async def _membership_lookup(tenant_id: str, actor_id: str, jti: str | None):
        return memberships.get((tenant_id, actor_id))

    async def _require_editor(request: Request):
        return await verify_prod_auth(
            request,
            required_roles=("editor", "admin"),
            api_key_lookup=_api_key_lookup,
            membership_lookup=_membership_lookup,
            signing_secret=TEST_SECRET,
        )

    async def _require_viewer(request: Request):
        return await verify_prod_auth(
            request,
            required_roles=("viewer", "editor", "admin"),
            api_key_lookup=_api_key_lookup,
            membership_lookup=_membership_lookup,
            signing_secret=TEST_SECRET,
        )

    @app.post("/v2/write")
    async def _write_endpoint(ctx: ProdAuthContext = Depends(_require_editor)):
        return {
            "tenant_id": ctx.tenant_id,
            "actor_id": ctx.actor_id,
            "roles": list(ctx.roles),
        }

    @app.get("/v2/resource/{owner_tenant}")
    async def _read_endpoint(
        owner_tenant: str, ctx: ProdAuthContext = Depends(_require_viewer)
    ):
        assert_tenant_resource_access(ctx, owner_tenant)
        return {"tenant_id": ctx.tenant_id, "owner_tenant": owner_tenant}

    return app


def test_missing_and_spoofed_only_headers_return_401_no_store() -> None:
    app = _build_test_app(api_keys={}, memberships={})
    client = TestClient(app)

    resp = client.post(
        "/v2/write",
        headers={
            "X-Tenant-Id": "tenant-a",
            "X-Actor-Id": "spoofed-admin",
            "X-Actor-Roles": "admin,editor",
            "X-Actor-Permissions": "all",
        },
    )
    assert resp.status_code == 401
    assert resp.json()["code"] == "UNAUTHENTICATED"
    assert resp.headers.get("cache-control") == "no-store"


def test_api_key_sha256_lookup_succeeds_and_blocks_tenant_header_mismatch() -> None:
    raw_key = "ak_live_tenant_alpha_secret_12345"
    app = _build_test_app(
        api_keys={
            hash_api_key(raw_key): {
                "id": "prod_api_key:1",
                "tenant_id": "tenant-alpha",
                "actor_id": "user-1",
                "roles": ["editor"],
                "revoked": False,
            }
        },
        memberships={
            ("tenant-alpha", "user-1"): {
                "actor_id": "user-1",
                "tenant_id": "tenant-alpha",
                "active": True,
                "roles": ["editor"],
            }
        },
    )
    client = TestClient(app)

    ok = client.post("/v2/write", headers={"X-API-Key": raw_key})
    assert ok.status_code == 200
    assert ok.json()["tenant_id"] == "tenant-alpha"

    mismatch = client.post(
        "/v2/write",
        headers={"X-API-Key": raw_key, "X-Tenant-Id": "tenant-beta"},
    )
    assert mismatch.status_code == 403
    assert mismatch.json()["code"] == "TENANT_HEADER_MISMATCH"
    assert mismatch.headers.get("cache-control") == "no-store"


def test_revoked_api_key_returns_401() -> None:
    raw_key = "ak_revoked_999"
    app = _build_test_app(
        api_keys={
            hash_api_key(raw_key): {
                "id": "prod_api_key:2",
                "tenant_id": "tenant-alpha",
                "actor_id": "user-1",
                "roles": ["admin"],
                "revoked": True,
            }
        },
        memberships={},
    )
    client = TestClient(app)
    resp = client.post("/v2/write", headers={"X-API-Key": raw_key})
    assert resp.status_code == 401
    assert resp.json()["code"] == "UNAUTHENTICATED"


def test_signed_bearer_and_cookie_tokens_enforce_membership_roles_and_cross_tenant() -> (
    None
):
    token = issue_signed_session_token(
        tenant_id="tenant-alpha",
        actor_id="viewer-1",
        roles=["admin"],  # token claims cannot override DB membership roles
        signing_secret=TEST_SECRET,
    )
    app = _build_test_app(
        api_keys={},
        memberships={
            ("tenant-alpha", "viewer-1"): {
                "tenant_id": "tenant-alpha",
                "actor_id": "viewer-1",
                "roles": ["viewer"],
                "active": True,
            }
        },
    )
    client = TestClient(app)

    # Viewer cannot write even if token claimed admin
    denied_write = client.post(
        "/v2/write", headers={"Authorization": f"Bearer {token}"}
    )
    assert denied_write.status_code == 403
    assert denied_write.json()["code"] == "FORBIDDEN_ROLE"
    assert denied_write.headers.get("cache-control") == "no-store"

    # Viewer can read own tenant resource via session cookie
    client.cookies.set(SESSION_COOKIE_NAME, token)
    ok_read = client.get("/v2/resource/tenant-alpha")
    assert ok_read.status_code == 200

    # Cross-tenant resource read fails closed with 403 TENANT_MISMATCH
    cross_tenant = client.get("/v2/resource/tenant-beta")
    assert cross_tenant.status_code == 403
    assert cross_tenant.json()["code"] == "TENANT_MISMATCH"


def test_empty_roles_fail_closed_403() -> None:
    raw_key = "ak_empty_roles"
    app = _build_test_app(
        api_keys={
            hash_api_key(raw_key): {
                "id": "prod_api_key:3",
                "tenant_id": "tenant-alpha",
                "actor_id": "user-empty",
                "roles": [],
                "revoked": False,
            }
        },
        memberships={},
    )
    client = TestClient(app)
    resp = client.get("/v2/resource/tenant-alpha", headers={"X-API-Key": raw_key})
    assert resp.status_code == 403
    assert resp.json()["code"] == "FORBIDDEN_ROLE"


def test_tampered_and_expired_tokens_fail_closed_401(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = issue_signed_session_token(
        tenant_id="tenant-alpha",
        actor_id="user-1",
        roles=["editor"],
        ttl_seconds=60,
        signing_secret=TEST_SECRET,
    )
    tampered = token[:-3] + "AAA"
    with pytest.raises(ProdAuthError) as exc_info:
        verify_signed_session_token(tampered, signing_secret=TEST_SECRET)
    assert exc_info.value.status_code == 401

    expired = issue_signed_session_token(
        tenant_id="tenant-alpha",
        actor_id="user-1",
        roles=["editor"],
        ttl_seconds=1,
        signing_secret=TEST_SECRET,
    )
    deadline = verify_signed_session_token(expired, signing_secret=TEST_SECRET)["exp"]
    monkeypatch.setattr(time, "time", lambda: deadline)
    with pytest.raises(ProdAuthError, match="expired") as exc_info:
        verify_signed_session_token(expired, signing_secret=TEST_SECRET)
    assert exc_info.value.status_code == 401


def test_validated_signing_secret_rejects_missing_or_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPEN_NOTEBOOK_ENCRYPTION_KEY", raising=False)
    with pytest.raises(ProdAuthError) as exc_missing:
        get_validated_signing_secret()
    assert exc_missing.value.status_code == 401

    monkeypatch.setenv("OPEN_NOTEBOOK_ENCRYPTION_KEY", "change-me-to-a-secret-string")
    with pytest.raises(ProdAuthError) as exc_default:
        get_validated_signing_secret()
    assert exc_default.value.status_code == 401

    monkeypatch.setenv("OPEN_NOTEBOOK_ENCRYPTION_KEY", TEST_SECRET_RAW)
    assert len(get_validated_signing_secret()) == 32


@pytest.mark.parametrize(
    "expiry", ["bad", "", [], "2000-01-01T00:00:00Z", float("nan")]
)
def test_malformed_or_expired_api_key_is_rejected(expiry: object) -> None:
    app = _build_test_app(
        api_keys={
            hash_api_key("key"): {
                "revoked": False,
                "expires_at": expiry,
                "tenant_id": "a",
                "actor_id": "b",
                "roles": ["editor"],
            }
        },
        memberships={
            ("a", "b"): {
                "tenant_id": "a",
                "actor_id": "b",
                "roles": ["editor"],
                "active": True,
            }
        },
    )
    assert (
        TestClient(app).post("/v2/write", headers={"X-API-Key": "key"}).status_code
        == 401
    )


def test_cookie_mutation_requires_same_origin_and_active_membership() -> None:
    membership = {
        "tenant_id": "a",
        "actor_id": "b",
        "roles": ["editor"],
        "active": True,
    }
    app = _build_test_app(api_keys={}, memberships={("a", "b"): membership})
    client = TestClient(app)
    client.cookies.set(
        SESSION_COOKIE_NAME,
        issue_signed_session_token(
            tenant_id="a", actor_id="b", roles=["editor"], signing_secret=TEST_SECRET
        ),
    )
    assert client.post("/v2/write").status_code == 403
    assert (
        client.post(
            "/v2/write", headers={"Origin": "https://elsewhere.example"}
        ).status_code
        == 403
    )
    headers = {"Origin": "http://testserver"}
    assert client.post("/v2/write", headers=headers).status_code == 200
    membership["active"] = False
    assert client.post("/v2/write", headers=headers).status_code == 403
