import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.main import unavailable_handler
from core.prod_kernel import (
    AdaptiveTokenBucket,
    CloudEventEnvelope,
    OtelSpanRingBuffer,
    PersistedFeatureRecord,
    SurrealStateRepository,
    compute_audit_checksum,
    validate_status_transition,
)
from open_notebook.exceptions import (
    ConflictError,
    InvalidInputError,
    ServiceUnavailableError,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "ledger",
    [
        [],
        [{"run_id": "saved", "units": 4}],
        [{"run_id": "unrelated", "units": 3}],
    ],
)
async def test_metered_replay_requires_original_charge(
    monkeypatch: pytest.MonkeyPatch, ledger: list[dict[str, object]]
) -> None:
    repository = SurrealStateRepository("feature", "test")
    request = PersistedFeatureRecord(
        tenant_id="a",
        id="retry",
        idempotency_key="request",
        request_fingerprint="one",
        status="new",
        payload_json="{}",
        audit_checksum="digest",
    )
    saved = {**request.model_dump(), "run_id": "saved"}
    execute = AsyncMock(side_effect=[[], [saved], ledger])
    monkeypatch.setattr(repository, "_execute_query", execute)
    with pytest.raises(ConflictError, match="charge"):
        await repository.create(request, usage_units=3)
    assert execute.await_count == 3
    tenant, query, bindings = execute.await_args_list[-1].args
    assert tenant == "a"
    assert query.startswith("SELECT ")
    assert bindings == {
        "tenant_id": "a",
        "feature_id": "test",
        "idempotency_key": "request",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("decision", [[{}], [{"limited": "false"}], [{}, {}]])
async def test_invalid_admission_response_stops_before_data_access(
    monkeypatch: pytest.MonkeyPatch, decision: list[dict[str, object]]
) -> None:
    repo = SurrealStateRepository("feature", "test")
    query = AsyncMock(return_value=decision)
    monkeypatch.setattr(repo, "_query", query)
    with pytest.raises(ServiceUnavailableError, match="Admission"):
        await repo.list_by_tenant("tenant")
    assert query.await_count == 1
    assert "tenant" in repo.degraded_tenants


@pytest.mark.asyncio
async def test_empty_probe_and_malformed_query_are_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = SurrealStateRepository("feature", "test")
    query = AsyncMock(side_effect=[[], ["unexpected"]])
    monkeypatch.setattr("core.prod_kernel.repo_query", query)
    with pytest.raises(ServiceUnavailableError, match="Admission"):
        await repo.probe_healthz("tenant")
    with pytest.raises(ServiceUnavailableError, match="Admission"):
        await repo.list_by_tenant("tenant")
    assert query.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("retriable", [True, False])
async def test_retry_only_known_write_conflicts(
    monkeypatch: pytest.MonkeyPatch, retriable: bool
) -> None:
    repo = SurrealStateRepository("feature", "test")
    reason = "Write conflict" if retriable else "Lost transaction acknowledgement"
    query = AsyncMock(side_effect=[RuntimeError(reason), [{"ok": True}]])
    monkeypatch.setattr("core.prod_kernel.repo_query", query)
    if retriable:
        assert await repo._query("CREATE feature", {}, 1000) == [{"ok": True}]
        assert query.await_count == 2
    else:
        with pytest.raises(RuntimeError, match=reason):
            await repo._query("CREATE feature", {}, 1000)
        assert query.await_count == 1


@pytest.mark.asyncio
async def test_debit_requires_explicit_receipt(monkeypatch: pytest.MonkeyPatch) -> None:
    repo = SurrealStateRepository("feature", "test")
    query = AsyncMock(return_value=[])
    monkeypatch.setattr("core.prod_kernel.repo_query", query)
    repo.rate_limiter.consume("tenant")
    with pytest.raises(ServiceUnavailableError, match="Admission"):
        await repo.get_by_idempotency_key("tenant", "request")
    assert query.await_count == 1
    assert query.await_args_list[0].args[1]["cost"] == 1


@pytest.mark.asyncio
async def test_retry_only_policy_creation_races(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = SurrealStateRepository("feature", "test")
    duplicate = RuntimeError("Database record prod_policy:test already exists")
    receipt = {
        "opened": 0,
        "failures": 0,
        "limited": False,
        "claimed": False,
        "lease": 0,
    }
    query = AsyncMock(side_effect=[duplicate, [receipt], duplicate])
    monkeypatch.setattr("core.prod_kernel.repo_query", query)
    await repo._policy("tenant", "admit", cost=1)
    assert query.await_count == 2
    assert query.await_args_list[0] == query.await_args_list[1]
    with pytest.raises(RuntimeError, match="already exists"):
        await repo._query("CREATE feature", {}, 1000)
    assert query.await_count == 3


@pytest.mark.parametrize("cost", [0, -1, float("nan"), float("inf")])
def test_invalid_charges(cost: float) -> None:
    with pytest.raises(InvalidInputError):
        AdaptiveTokenBucket().consume("tenant", cost)


@pytest.mark.asyncio
async def test_parallel_requests_cannot_swap_debits() -> None:
    limiter = AdaptiveTokenBucket()

    async def pay(tenant: str, cost: int) -> float:
        limiter.consume(tenant, cost)
        await asyncio.sleep(0)
        limiter.consume(tenant)
        return limiter.take(tenant)

    assert await asyncio.gather(pay("a", 1), pay("b", 2)) == [2, 3]
    limiter.consume("a")
    with pytest.raises(InvalidInputError):
        limiter.take("b")
    assert limiter.take("a") == 0


@pytest.mark.asyncio
async def test_no_implicit_fallback_or_volatile_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ALLOW_DEGRADED_FALLBACK", raising=False)
    monkeypatch.setenv("SURREAL_URL", "ws://127.0.0.1:1/rpc")
    repo = SurrealStateRepository("feature", "test", connect_timeout_ms=100)
    with pytest.raises(ServiceUnavailableError):
        await repo.list_by_tenant("a", allow_degraded_fallback=True)
    monkeypatch.setenv("ALLOW_DEGRADED_FALLBACK", "true")
    assert await repo.list_by_tenant("a", allow_degraded_fallback=True) == []
    assert "a" in repo.degraded_tenants
    with pytest.raises(ServiceUnavailableError):
        await repo.list_by_tenant("a")
    with pytest.raises(ServiceUnavailableError):
        await repo.create(
            PersistedFeatureRecord(
                tenant_id="a",
                id="r",
                idempotency_key="test",
                request_fingerprint="one",
                status="new",
                payload_json="{}",
                audit_checksum="a",
            )
        )
    with pytest.raises(ServiceUnavailableError):
        await repo.record_immutable_usage(
            tenant_id="a", run_id="r", units=1, idempotency_key="key"
        )


@pytest.mark.asyncio
async def test_invalid_storage_requests_never_reach_a_transaction() -> None:
    with pytest.raises(ValueError):
        SurrealStateRepository("foo; DELETE bar", "test")
    repo = SurrealStateRepository("feature", "test")
    for table in ["x; DELETE x", "prod_usage_ledger", "prod_api_key"]:
        with pytest.raises(InvalidInputError):
            await repo.soft_delete_cascade("tenant", "parent", child_tables=[table])
    for limit, offset in [(0, 0), (201, 0), (1, -1)]:
        with pytest.raises(InvalidInputError):
            await repo.list_by_tenant("tenant", limit=limit, offset=offset)
    with pytest.raises(InvalidInputError):
        await repo.record_immutable_usage(
            tenant_id="a", run_id="r", units=0, idempotency_key="key"
        )


def test_storage_http_error_is_retryable_and_redacted() -> None:
    app = FastAPI()
    app.add_exception_handler(ServiceUnavailableError, unavailable_handler)

    @app.get("/")
    def unavailable() -> None:
        raise ServiceUnavailableError("private tenant information")

    response = TestClient(app).get("/")
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["retry-after"] == "15"
    assert "private" not in response.text


def test_audit_state_transitions_and_event_boundaries() -> None:
    with pytest.raises(ConflictError):
        validate_status_transition(
            "FLAGGED", " complete ", forbidden_transitions={"flagged": ["complete"]}
        )
    with pytest.raises(InvalidInputError):
        validate_status_transition("active", " ")
    assert validate_status_transition("new", " Ready ") == "ready"

    def checksum(tenant: str) -> str:
        return compute_audit_checksum(
            tenant_id=tenant,
            run_id="report",
            status="new",
            version=1,
            payload_json="{}",
        )

    assert checksum("a") == checksum("a") != checksum("b")
    event = CloudEventEnvelope(
        type="run.created",
        source="/studio",
        subject="run",
        data={"message": "one\ntwo"},
    )
    frame = event.to_sse_frame()
    assert frame.endswith("\n\n")
    assert json.loads(frame.split("data: ", 1)[1])["id"] == event.id
    buffer = OtelSpanRingBuffer(2)
    for name in ("first", "second", "third"):
        buffer.emit(name, {})
    assert [s["name"] for s in buffer.snapshot()] == ["second", "third"]
    assert buffer.dropped_count == 1
