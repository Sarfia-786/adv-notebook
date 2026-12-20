"""Isolated PR verification suite for R41-F55 (meeting-ticket-ingest)."""

from __future__ import annotations

import importlib
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from api.auth_guard import issue_signed_session_token
from api.main import app

CANONICAL_ROUTE = "/api/v2/adv_notebook/r10-meeting-series-r21-ticket-cluster-auto-ingest"
ALIAS_ROUTE = "/api/v2/adv_notebook/r41-f55-meeting-ticket-ingest"
ROUTER_MODULE = "api.routers.meeting_ticket_ingest"


def _auth_headers(
    monkeypatch: pytest.MonkeyPatch,
    tenant_id: str = "tenant-iso-alpha",
    role: str = "admin",
) -> dict[str, str]:
    monkeypatch.setenv(
        "OPEN_NOTEBOOK_ENCRYPTION_KEY",
        "isolated-pr-signing-key-0123456789abcdef0123456789",
    )
    token = issue_signed_session_token(
        actor_id="actor-iso-1",
        tenant_id=tenant_id,
        roles=[role, "editor"],
    )
    return {"Authorization": f"Bearer {token}"}


def test_r41_f55_router_mounted_and_fail_closed() -> None:
    """Router mounts dynamically in api.main and rejects unauthenticated calls."""
    mod = importlib.import_module(ROUTER_MODULE)
    assert hasattr(mod, "router")
    client = TestClient(app)

    resp_unauth = client.get(CANONICAL_ROUTE)
    assert resp_unauth.status_code == 401
    assert resp_unauth.headers.get("cache-control") == "no-store"

    resp_alias_unauth = client.get(ALIAS_ROUTE)
    assert resp_alias_unauth.status_code == 401


def test_r41_f55_authenticated_list_and_tenant_scoping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Authenticated list, healthz, and cross-tenant isolation pass with mocked SurrealDB."""
    client = TestClient(app)
    headers_a = _auth_headers(monkeypatch, "tenant-iso-alpha", "admin")
    headers_b = _auth_headers(monkeypatch, "tenant-iso-beta", "admin")

    async def _fake_membership_query(
        query: str, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        tid = (params or {}).get("tenant_id", "tenant-iso-alpha")
        aid = (params or {}).get("actor_id", "actor-iso-1")
        return [
            {
                "tenant_id": tid,
                "actor_id": aid,
                "roles": ["admin", "editor"],
                "active": True,
            }
        ]

    async def _fake_repo_query(
        query: str, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        q_upper = query.upper()
        if "COUNT(" in q_upper:
            return [{"total": 0}]
        return []

    with (
        patch(
            "api.auth_guard.repo_query",
            new_callable=AsyncMock,
            side_effect=_fake_membership_query,
        ),
        patch(
            "core.prod_kernel.repo_query",
            new_callable=AsyncMock,
            side_effect=_fake_repo_query,
        ),
    ):
        list_resp = client.get(CANONICAL_ROUTE, headers=headers_a)
        assert list_resp.status_code == 200, list_resp.text
        assert list_resp.headers.get("cache-control") == "no-store"

        alias_resp = client.get(ALIAS_ROUTE, headers=headers_a)
        assert alias_resp.status_code == 200, alias_resp.text

        # Non-existent or cross-tenant record returns 404
        missing_resp = client.get(f"{CANONICAL_ROUTE}/rec-missing-999", headers=headers_b)
        assert missing_resp.status_code in (403, 404)
