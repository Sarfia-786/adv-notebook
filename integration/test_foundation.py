"""Real SurrealDB, never the configured application namespace."""

import asyncio
import os
import secrets
import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from api.auth_guard import hash_api_key, issue_signed_session_token, revoke_session_jti
from api.main import app
from core.prod_kernel import (
    AdaptiveTokenBucket,
    PersistedFeatureRecord,
    SurrealStateRepository,
)
from open_notebook.database.async_migrate import AsyncMigration, AsyncMigrationManager
from open_notebook.database.repository import repo_query
from open_notebook.exceptions import (
    ConflictError,
    NotFoundError,
    RateLimitError,
    ServiceUnavailableError,
)

TABLE = "adv_notebook_core_f01_state_f01"
CATALOG = "/api/v2/adv_notebook/catalog"


@pytest.fixture(scope="module", autouse=True)
def live_database() -> Generator[None, None, None]:
    if not os.environ.get("SURREAL_URL", "").startswith(
        ("ws://127.0.0.1:", "ws://localhost:")
    ):
        pytest.fail("Start an isolated loopback SurrealDB with SURREAL_URL set")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SURREAL_NAMESPACE", "ci_" + uuid.uuid4().hex)
        patch.setenv("SURREAL_DATABASE", "foundation")
        patch.setenv("OPEN_NOTEBOOK_ENCRYPTION_KEY", secrets.token_hex(32))
        patch.setenv("ALLOW_DEGRADED_FALLBACK", "false")
        asyncio.run(AsyncMigrationManager().run_migration_up())
        yield


def repository() -> SurrealStateRepository:
    return SurrealStateRepository(TABLE, "R41-F01")


def record(tenant: str, run_id: str = "run-one") -> PersistedFeatureRecord:
    return PersistedFeatureRecord(
        id=run_id,
        tenant_id=tenant,
        idempotency_key="request",
        request_fingerprint="one",
        status="completed",
        payload_json="{}",
        audit_checksum="digest",
    )


@pytest.mark.asyncio
async def test_round_trip_and_rollback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SURREAL_DATABASE", "roundtrip")
    manager = AsyncMigrationManager()
    assert len(manager.up_migrations) == len(manager.down_migrations) == 45
    for forward in (True, False, True):
        migrations = (
            manager.up_migrations
            if forward
            else list(reversed(manager.down_migrations))
        )
        for n, migration in enumerate(migrations, 1):
            await migration.run(forward)
            assert await manager.get_current_version() == (n if forward else 45 - n)
        tables = (await repo_query("INFO FOR DB"))["tables"]  # type: ignore[call-overload]
        assert sum(name.startswith("adv_notebook_") for name in tables) == (
            80 if forward else 0
        )
        assert ("prod_policy" in tables) == forward
    with pytest.raises(RuntimeError, match="Migration 46"):
        await AsyncMigration("CREATE rollback_probe:test; THROW 'abort';").run()
    assert await manager.get_current_version() == 45
    assert await repo_query("SELECT * FROM rollback_probe") == []


@pytest.mark.asyncio
async def test_key_replay_race_updates_cascade_and_immutable_usage() -> None:
    a, b = repository(), repository()
    first, second = await asyncio.gather(
        a.create(record("team", "left"), usage_units=2),
        b.create(record("team", "right"), usage_units=2),
    )
    assert first.id == second.id
    assert await a.get_by_id("other", first.id) is None
    assert await b.create(record("other", first.id)) == await a.get_by_id(
        "other", first.id
    )
    with pytest.raises(ConflictError):
        await b.create(record("team").model_copy(update={"request_fingerprint": "two"}))
    assert await a.count_by_tenant("team", status="completed") == 1
    assert await b.list_by_tenant("team", limit=1, offset=1) == []
    writes = await asyncio.gather(
        *(
            r.update_with_optimistic_lock(
                tenant_id="team",
                run_id=first.id,
                expected_version=1,
                status="archived",
                payload_json="{}",
                audit_checksum="next",
            )
            for r in (a, b)
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(w, ConflictError) for w in writes) == 1, writes
    assert [w.version for w in writes if isinstance(w, PersistedFeatureRecord)] == [2]
    await repo_query(
        "CREATE children SET tenant_id='team', parent_run_id=$run", {"run": first.id}
    )
    await repo_query(
        "CREATE children SET tenant_id='other', parent_run_id=$run", {"run": first.id}
    )
    assert await a.soft_delete_cascade("team", first.id, child_tables=["children"])
    assert [
        r["tenant_id"]
        for r in await repo_query("SELECT * FROM children WHERE deleted_at=NONE")
    ] == ["other"]
    with pytest.raises(NotFoundError):
        await b.soft_delete_cascade("team", first.id)
    with pytest.raises(ConflictError):
        await b.create(record("team"))
    assert await a.list_by_tenant("team") == []
    entry = await b.record_immutable_usage(
        tenant_id="team", run_id=first.id, units=2, idempotency_key="request"
    )
    assert entry["units"] == 2
    with pytest.raises(ConflictError):
        await a.record_immutable_usage(
            tenant_id="team", run_id=first.id, units=3, idempotency_key="request"
        )
    for sql in ("UPDATE prod_usage_ledger SET units=0", "DELETE prod_usage_ledger"):
        with pytest.raises(RuntimeError):
            await repo_query(sql)
    assert [
        r["units"]
        for r in await repo_query(
            "SELECT * FROM prod_usage_ledger WHERE tenant_id='team'"
        )
    ] == [2]


@pytest.mark.asyncio
async def test_metered_replay_across_workers_never_changes_the_charge() -> None:
    first, retry = repository(), repository()
    original = await first.create(record("paid"), usage_units=2)
    assert await retry.create(record("paid", "other"), usage_units=2) == original
    with pytest.raises(ConflictError, match="charge"):
        await retry.create(record("paid", "another"), usage_units=3)
    free = await first.create(record("free"))
    with pytest.raises(ConflictError, match="charge"):
        await retry.create(record("free"), usage_units=2)
    query = "SELECT run_id, units FROM prod_usage_ledger WHERE tenant_id=$tenant"
    assert await repo_query(query, {"tenant": "paid"}) == [
        {"run_id": original.id, "units": 2}
    ]
    assert await repo_query(query, {"tenant": "free"}) == []
    assert await first.get_by_id("free", free.id) == free


@pytest.mark.asyncio
async def test_cross_replica_budget_and_circuit_recovery() -> None:
    async def request(tenant: str) -> int:
        r = repository()
        r.rate_limiter = AdaptiveTokenBucket(2, 0)
        r.rate_limiter.consume(tenant)
        try:
            await r.get_by_idempotency_key(tenant, "id")
            return 200
        except RateLimitError:
            return 429

    for index in range(8):
        tenant = f"limited-{index}"
        responses = await asyncio.gather(*(request(tenant) for _ in range(6)))
        assert sorted(responses) == [200, 200, 429, 429, 429, 429]
        assert await repo_query(
            "SELECT tokens FROM type::thing('prod_policy', ['R41-F01', $tenant])",
            {"tenant": tenant},
        ) == [{"tokens": 0.0}]
        assert await request(tenant) == 429
    assert await repository().list_by_tenant("independent") == []
    for _ in range(5):
        with pytest.raises(ServiceUnavailableError):
            await repository()._execute_query("fault", "THROW 'storage error'", {})
    with pytest.raises(ServiceUnavailableError, match="circuit"):
        await repository().list_by_tenant("fault")
    await repo_query(
        "UPDATE type::thing('prod_policy',['R41-F01','fault']) SET opened_ms -= 31000"
    )
    assert await repository().list_by_tenant("fault") == []
    assert (await repository().probe_healthz("fault"))["circuit_state"] == "closed"
    assert not (await repository().probe_healthz("fault"))["probed"]


@pytest.mark.asyncio
async def test_real_credentials_membership_revocation_and_outage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = secrets.token_urlsafe()
    await repo_query(
        "CREATE prod_api_key SET tenant_id='alpha',actor_id='user',lookup_hash=$hash,roles=['editor','viewer'],created_at='now'",
        {"hash": hash_api_key(key)},
    )
    client = TestClient(app)
    assert client.get(CATALOG).status_code == 401
    headers = {"X-API-Key": key}
    assert client.get(CATALOG, headers=headers).status_code == 403
    await repo_query(
        "CREATE prod_tenant_membership SET tenant_id='alpha',actor_id='user',roles=['editor'],created_at='now',updated_at='now'"
    )
    response = client.get(CATALOG, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["can_write"]
    assert key not in response.text and response.headers["cache-control"] == "no-store"
    assert (
        client.get(CATALOG, headers={**headers, "X-Tenant-Id": "beta"}).status_code
        == 403
    )
    await repo_query("UPDATE prod_tenant_membership SET roles=['viewer']")
    assert not client.get(CATALOG, headers=headers).json()["can_write"]
    token = issue_signed_session_token(
        tenant_id="alpha", actor_id="user", roles=["admin"], jti="one"
    )
    bearer = {"Authorization": "Bearer " + token}
    assert not client.get(CATALOG, headers=bearer).json()["can_write"]
    await revoke_session_jti("one")
    assert TestClient(app).get(CATALOG, headers=bearer).status_code == 401
    await repo_query("UPDATE prod_api_key SET revoked=true")
    assert client.get(CATALOG, headers=headers).status_code == 401
    monkeypatch.setenv("SURREAL_URL", "ws://127.0.0.1:1/rpc")
    assert client.get(CATALOG, headers=headers).status_code == 503
    with pytest.raises(ServiceUnavailableError):
        await repository().create(record("fault"))
