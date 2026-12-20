import asyncio
import json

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
