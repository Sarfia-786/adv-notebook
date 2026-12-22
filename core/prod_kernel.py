"""Shared Production Kernel for Adv Notebook (`R41` Core-Unique features).

Provides:
- Live async SurrealDB state repository (`SurrealStateRepository`) wired directly to
  `open_notebook.database.repository.repo_query` with composite tenant scoping,
  optimistic locking (`expected_version` -> `ConflictError`), soft-delete cascade
  (`deleted_at`, preventing resurrection), filtered pagination + total count, and
  idempotent immutable `prod_usage_ledger` writes (DELETE never refunds consumed units).
- SurrealDB-backed rate limits and sliding-window breakers shared across processes.
- Real cryptography helpers (`sha256_hex`, `hmac_sha256_hex`, `aes_gcm_encrypt`,
  `aes_gcm_decrypt`, `verify_ed25519_signature`).
- CloudEvents 1.0 structured envelope builder & SSE formatter.
- `[SES-2]` `StructuredErrorEnvelope` & sanitized error helper (never leaks raw
  exception traces in HTTP 500 responses).
- State-machine transition guard (`validate_status_transition`).
- Bounded 1000-event `OtelSpanRingBuffer` with drop counter & OTel tracer bridge.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import math
import os
import random
import re
import time
import uuid
from collections import deque
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Mapping, Optional, Sequence

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from loguru import logger
from pydantic import BaseModel, Field

from open_notebook.database.repository import repo_query
from open_notebook.exceptions import (
    ConflictError,
    DatabaseOperationError,
    InvalidInputError,
    NotFoundError,
    RateLimitError,
    ServiceUnavailableError,
)

_OTEL_TRACE: Any
try:
    from opentelemetry import trace as _OTEL_TRACE  # type: ignore[import-not-found]
except ImportError:
    _OTEL_TRACE = None

SCHEMA_VERSION = "internal.core.v1"
CANONICAL_OWNER = "R41"
DEFAULT_CONNECT_TIMEOUT_MS = 1500
DEFAULT_SYNC_TIMEOUT_MS = 5000
DEFAULT_MEDIA_PDF_TIMEOUT_MS = 30000
CIRCUIT_FAILURE_THRESHOLD = 5
CIRCUIT_RECOVERY_SECONDS = 30.0
HEALTHZ_PROBE_INTERVAL_SECONDS = 15.0
OTEL_RING_BUFFER_CAPACITY = 1000
GENESIS_CHECKSUM = "0" * 64
_SAFE_TABLE_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_hex(data: bytes | str) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def hmac_sha256_hex(secret: bytes, payload: bytes | str) -> str:
    raw = payload.encode("utf-8") if isinstance(payload, str) else payload
    return hmac.new(secret, raw, hashlib.sha256).hexdigest()


def verify_hmac_sha256(secret: bytes, payload: bytes | str, digest_hex: str) -> bool:
    expected = hmac_sha256_hex(secret, payload)
    return hmac.compare_digest(expected, digest_hex)


def aes_gcm_encrypt(
    key_32: bytes, plaintext: bytes, aad: bytes = b""
) -> dict[str, str]:
    """Encrypt bytes with AES-256-GCM using a 96-bit CSPRNG nonce."""
    if len(key_32) != 32:
        raise InvalidInputError("AES-256-GCM requires a 32-byte key.")
    nonce = os.urandom(12)
    ct = AESGCM(key_32).encrypt(nonce, plaintext, aad or None)
    return {
        "alg": "AES-256-GCM",
        "nonce_b64": base64.b64encode(nonce).decode("ascii"),
        "ciphertext_b64": base64.b64encode(ct).decode("ascii"),
    }


def aes_gcm_decrypt(key_32: bytes, envelope: dict[str, str], aad: bytes = b"") -> bytes:
    """Decrypt an AES-256-GCM envelope produced by `aes_gcm_encrypt`."""
    if len(key_32) != 32:
        raise InvalidInputError("AES-256-GCM requires a 32-byte key.")
    nonce = base64.b64decode(envelope["nonce_b64"])
    ct = base64.b64decode(envelope["ciphertext_b64"])
    return AESGCM(key_32).decrypt(nonce, ct, aad or None)


def verify_ed25519_signature(
    public_key_b64: str, message: bytes, signature_b64: str
) -> bool:
    """Verify an Ed25519 signature over `message` using standard cryptography."""
    try:
        pub = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
        sig = base64.b64decode(signature_b64)
        pub.verify(sig, message)
        return True
    except Exception:
        return False


def compute_audit_checksum(
    *,
    tenant_id: str,
    run_id: str,
    status: str,
    version: int,
    payload_json: str,
    previous_checksum: str = GENESIS_CHECKSUM,
) -> str:
    material = canonical_json(
        {
            "tenant_id": tenant_id,
            "run_id": run_id,
            "status": status,
            "version": version,
            "payload_sha256": sha256_hex(payload_json),
            "previous_checksum": previous_checksum,
        }
    )
    return sha256_hex(material)


def validate_status_transition(
    current_status: str,
    requested_status: str,
    *,
    forbidden_transitions: Optional[Mapping[str, Sequence[str]]] = None,
) -> str:
    """Enforce state-machine invariants so callers cannot bypass failed/flagged audits."""
    cur = current_status.strip().lower()
    req = requested_status.strip().lower()
    if not req:
        raise InvalidInputError("Status transition target must be non-empty.")
    if forbidden_transitions:
        blocked = {s.lower() for s in forbidden_transitions.get(cur, ())}
        if req in blocked:
            raise ConflictError(f"Illegal status transition from '{cur}' to '{req}'.")
    return req


class CircuitState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


# Each policy decision uses the database clock and one serializable update.
# Every debit must return its admission decision.
_POLICY_SQL = """
BEGIN;
LET $key = type::thing('prod_policy', [$scope, $tenant]);
LET $now = time::millis(time::now());
LET $p = (SELECT * FROM ONLY $key);
LET $elapsed = math::max([0, $now - ($p.last_ms ?? $now)]);
LET $budget = math::min([$capacity, ($p.tokens ?? $capacity) + $elapsed * $refill / 1000.0f]);
LET $errors = array::filter(($p.failures ?? []), |$t| $t > time::millis(time::now()) - 30000);
LET $since = $p.opened_ms ?? 0;
LET $last = $p.probe_ms ?? 0;
LET $blocked = $since > 0 AND ($now - $since < $window_ms OR $now - $last < $probe_interval);
LET $probe = $action = 'probe' AND $now - $last >= $probe_interval;
LET $recovery = $since > 0 AND !$blocked;
LET $reset = $action = 'recovered' AND $last = $lease;
LET $failed = $action = 'failure';
LET $limited = $budget < $cost;
LET $debit = IF !$limited AND !$blocked THEN $cost ELSE 0 END;
LET $next = IF $reset THEN [] ELSE IF $failed THEN array::append($errors, $now) ELSE $errors END;
LET $trip = $failed AND (array::len($next) >= $threshold OR $since > 0);
LET $open = IF $trip THEN $now ELSE IF $reset THEN 0 ELSE $since END;
LET $claim = $probe OR ($action = 'admit' AND $recovery AND !$limited);
LET $stamp = IF $claim THEN $now ELSE $last END;
IF $failed OR $reset OR $claim OR $debit > 0 {
    LET $state = {tokens: <float>($budget - $debit), last_ms: $now, failures: $next, opened_ms: $open, probe_ms: $stamp};
    LET $written = IF $p = NONE THEN
        (CREATE $key CONTENT $state)
    ELSE
        (UPDATE $key CONTENT $state WHERE last_ms = $p.last_ms AND tokens = $p.tokens
            AND opened_ms = $p.opened_ms AND probe_ms = $p.probe_ms AND failures = $p.failures)
    END;
    IF array::len($written) != 1 { THROW 'Policy write conflict'; };
};
RETURN IF $cost > 0 OR $open > 0 OR $limited OR $action != 'admit' OR array::len($next) > 0 THEN [{ opened: $open, failures: array::len($next), limited: $limited, claimed: $claim, lease: $stamp }] ELSE [] END;
COMMIT;
"""


@dataclass(frozen=True)
class CircuitSnapshot:
    state: CircuitState = CircuitState.CLOSED
    failure_count: int = 0
    lease: int = 0

    def allow_healthz_probe(self) -> bool:
        return bool(self.lease)


class AdaptiveTokenBucket:
    """Collect a service's synchronous debit for its next async repository call.

    No local balance or permission is cached. Each debit is admitted atomically
    with the breaker decision, before the caller can read or mutate a record.
    """

    def __init__(self, capacity: float = 120.0, refill_per_sec: float = 60.0) -> None:
        if (
            not math.isfinite(capacity)
            or capacity <= 0
            or not math.isfinite(refill_per_sec)
            or refill_per_sec < 0
        ):
            raise ValueError("Invalid rate limit")
        self.capacity = capacity
        self.refill_per_sec = refill_per_sec
        self._debit: ContextVar[tuple[str, float] | None] = ContextVar(
            "pending_debit", default=None
        )

    def consume(self, tenant_id: str, cost: float = 1.0) -> None:
        if not tenant_id.strip() or not math.isfinite(cost) or cost <= 0:
            raise InvalidInputError("Invalid tenant or token cost")
        prior = self._debit.get()
        self._debit.set(
            (tenant_id, cost + (prior[1] if prior and prior[0] == tenant_id else 0))
        )

    def take(self, tenant_id: str) -> float:
        pending = self._debit.get()
        self._debit.set(None)
        if pending and pending[0] != tenant_id:
            raise InvalidInputError("Rate-limit tenant mismatch")
        return pending[1] if pending else 0.0


class OtelSpanRingBuffer:
    """Bounded non-blocking 1000-event OTel span ring buffer with drop telemetry."""

    def __init__(self, capacity: int = OTEL_RING_BUFFER_CAPACITY) -> None:
        self._capacity = capacity
        self._spans: deque[dict[str, Any]] = deque(maxlen=capacity)
        self.dropped_count: int = 0

    def emit(
        self,
        name: str,
        attributes: Optional[dict[str, Any]] = None,
        duration_ms: float = 0.0,
        status: str = "OK",
    ) -> dict[str, Any]:
        if len(self._spans) >= self._capacity:
            self.dropped_count += 1
        span_record: dict[str, Any] = {
            "span_id": uuid.uuid4().hex[:16],
            "name": name,
            "status": status,
            "duration_ms": round(duration_ms, 3),
            "timestamp": utc_now_iso(),
            "attributes": dict(attributes or {}),
        }
        self._spans.append(span_record)
        if _OTEL_TRACE is not None:
            try:
                tracer = _OTEL_TRACE.get_tracer("adv_notebook.prod_kernel")
                with tracer.start_as_current_span(name) as span:
                    for k, v in span_record["attributes"].items():
                        span.set_attribute(k, str(v))
            except Exception as exc:
                logger.debug(f"OTel span bridge skipped: {exc}")
        return span_record

    def snapshot(self) -> list[dict[str, Any]]:
        return list(self._spans)

    def clear(self) -> None:
        self._spans.clear()
        self.dropped_count = 0

    @property
    def count(self) -> int:
        return len(self._spans)


class CloudEventEnvelope(BaseModel):
    """CloudEvents 1.0 structured event envelope for SSE & audit streams."""

    specversion: str = Field(default="1.0")
    id: str = Field(default_factory=lambda: f"evt-{uuid.uuid4().hex[:16]}")
    source: str
    type: str
    subject: str
    time: str = Field(default_factory=utc_now_iso)
    datacontenttype: str = Field(default="application/json")
    data: dict[str, Any] = Field(default_factory=dict)

    def to_sse_frame(self) -> str:
        return f"event: {self.type}\ndata: {self.model_dump_json()}\n\n"


class StructuredErrorEnvelope(BaseModel):
    code: str = "OWN08_PROVIDER_UNAVAILABLE"
    message: str
    retryable: bool = True
    degraded_fallback_used: bool = False
    correlation_id: str
    schema_version: str = SCHEMA_VERSION


def sanitize_internal_error(
    operation: str,
    exc: Exception,
    *,
    correlation_id: Optional[str] = None,
) -> dict[str, Any]:
    """Log raw exception server-side and return a safe `[SES-2]` error envelope."""
    cid = correlation_id or f"err-{uuid.uuid4().hex[:12]}"
    logger.error(f"[{cid}] {operation} failed: {exc}")
    return StructuredErrorEnvelope(
        code="OWN41_INTERNAL_ERROR",
        message=f"{operation} encountered an internal error.",
        retryable=True,
        degraded_fallback_used=False,
        correlation_id=cid,
    ).model_dump()


class PersistedFeatureRecord(BaseModel):
    """Normalized record stored in `adv_notebook_core_fXX_state_fXX`."""

    id: str
    tenant_id: str
    idempotency_key: str
    request_fingerprint: str
    status: str
    payload_json: str
    audit_checksum: str
    version: int = 1
    deleted_at: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


def _extract_rows(raw: Any) -> list[dict[str, Any]]:
    if not raw:
        return []
    if isinstance(raw, list):
        if (
            len(raw) == 1
            and isinstance(raw[0], dict)
            and isinstance(raw[0].get("result"), list)
        ):
            return [r for r in raw[0]["result"] if isinstance(r, dict)]
        return [r for r in raw if isinstance(r, dict)]
    return []


class SurrealStateRepository:
    """Tenant-scoped records with durable admission, idempotency and accounting."""

    def __init__(
        self,
        table_name: str,
        feature_id: str,
        *,
        connect_timeout_ms: int = DEFAULT_CONNECT_TIMEOUT_MS,
        sync_timeout_ms: int = DEFAULT_SYNC_TIMEOUT_MS,
        max_retries: int = 3,
    ) -> None:
        if not _SAFE_TABLE_RE.match(table_name):
            raise ValueError(f"Unsafe SurrealDB table name: {table_name!r}")
        self.table_name = table_name
        self.feature_id = feature_id
        self.connect_timeout_ms = connect_timeout_ms
        self.sync_timeout_ms = sync_timeout_ms
        self.max_retries = max_retries
        self._snapshot: ContextVar[tuple[str, CircuitSnapshot] | None] = ContextVar(
            "policy_snapshot", default=None
        )
        self.rate_limiter = AdaptiveTokenBucket()
        self.otel_buffer = OtelSpanRingBuffer()

    @property
    def degraded_tenants(self) -> set[str]:
        latest = self._snapshot.get()
        return (
            {latest[0]} if latest and latest[1].state != CircuitState.CLOSED else set()
        )

    def breaker_for(self, tenant_id: str) -> CircuitSnapshot:
        """Last decision for this task, used only for response telemetry."""
        latest = self._snapshot.get()
        return latest[1] if latest and latest[0] == tenant_id else CircuitSnapshot()

    async def _query(
        self, sql: str, params: dict[str, Any], timeout_ms: int
    ) -> list[dict[str, Any]]:
        # Only transactions known to have aborted may safely be retried.
        for attempt in range(self.max_retries + 1):
            try:
                raw = await asyncio.wait_for(repo_query(sql, params), timeout_ms / 1000)
                if not isinstance(raw, list):
                    raise DatabaseOperationError("Invalid result from shared storage")
                rows = _extract_rows(raw)
                if (
                    raw
                    and not rows
                    and not (
                        len(raw) == 1
                        and isinstance(raw[0], dict)
                        and raw[0].get("result") == []
                    )
                ):
                    raise DatabaseOperationError("Malformed result from shared storage")
                return rows
            except RuntimeError as exc:
                message = str(exc).lower()
                # Two clients can observe an absent bucket. Only retry this
                # specific insert conflict, never duplicate business writes.
                raced_creation = (
                    sql == _POLICY_SQL
                    and "prod_policy:" in message
                    and "already exists" in message
                )
                if attempt == self.max_retries or not (
                    raced_creation
                    or any(
                        word in message
                        for word in (
                            "transaction was cancelled",
                            "transaction was not successful",
                            "can be retried",
                            "write conflict",
                        )
                    )
                ):
                    raise
                await asyncio.sleep(random.uniform(0.005, 0.025) * (attempt + 1))
        raise DatabaseOperationError("Transaction attempts exhausted")

    async def _policy(
        self, tenant_id: str, action: str, cost: float = 0, lease: int = 0
    ) -> CircuitSnapshot:
        if not tenant_id.strip():
            raise InvalidInputError("A tenant is required")
        try:
            rows = await self._query(
                _POLICY_SQL,
                {
                    "scope": self.feature_id,
                    "tenant": tenant_id,
                    "action": action,
                    "cost": cost,
                    "lease": lease,
                    "capacity": self.rate_limiter.capacity,
                    "refill": self.rate_limiter.refill_per_sec,
                    "window_ms": int(CIRCUIT_RECOVERY_SECONDS * 1000),
                    "probe_interval": int(HEALTHZ_PROBE_INTERVAL_SECONDS * 1000),
                    "threshold": CIRCUIT_FAILURE_THRESHOLD,
                },
                self.connect_timeout_ms,
            )
            # Only unmetered reads can receive an empty admission response.
            # Every other decision, including probes, must carry its state.
            if not rows and action == "admit" and cost == 0:
                healthy = CircuitSnapshot()
                self._snapshot.set((tenant_id, healthy))
                return healthy
            if len(rows) != 1:
                raise DatabaseOperationError("Expected one admission decision")
            row = rows[0]
            if not (
                type(row.get("limited")) is bool
                and type(row.get("claimed")) is bool
                and all(
                    type(row.get(key)) is int and row[key] >= 0
                    for key in ("opened", "failures", "lease")
                )
            ):
                raise DatabaseOperationError("Invalid admission decision")
        except Exception as exc:
            self._snapshot.set((tenant_id, CircuitSnapshot(CircuitState.OPEN)))
            raise ServiceUnavailableError("Admission service unavailable") from exc
        state = CircuitState.CLOSED
        if row.get("opened"):
            state = CircuitState.HALF_OPEN if row.get("claimed") else CircuitState.OPEN
        snapshot = CircuitSnapshot(
            state,
            row.get("failures", 0),
            row.get("lease", 0) if row.get("claimed") else 0,
        )
        self._snapshot.set((tenant_id, snapshot))
        if action == "admit":
            if state == CircuitState.OPEN:
                raise ServiceUnavailableError("Service circuit open")
            if row.get("limited"):
                raise RateLimitError("Tenant rate limit exceeded")
        return snapshot

    async def probe_healthz(self, tenant_id: str) -> dict[str, Any]:
        started = time.perf_counter()
        snapshot = await self._policy(tenant_id, "probe")
        probed = bool(snapshot.lease)
        if probed:
            try:
                await self._query(
                    f"SELECT id FROM {self.table_name} WHERE tenant_id=$tenant LIMIT 1",
                    {"tenant": tenant_id},
                    self.connect_timeout_ms,
                )
            except Exception as exc:
                await self._policy(tenant_id, "failure")
                raise ServiceUnavailableError("Storage probe failed") from exc
            if snapshot.state == CircuitState.HALF_OPEN:
                snapshot = await self._policy(
                    tenant_id, "recovered", lease=snapshot.lease
                )
        return {
            "tenant_id": tenant_id,
            "feature_id": self.feature_id,
            "table_name": self.table_name,
            "circuit_state": snapshot.state.value,
            "degraded": snapshot.state != CircuitState.CLOSED,
            "failure_count": snapshot.failure_count,
            "probed": probed,
            "probe_latency_ms": round((time.perf_counter() - started) * 1000, 3),
            "otel_dropped_spans": self.otel_buffer.dropped_count,
        }

    async def _execute_query(
        self,
        tenant_id: str,
        sql: str,
        params: dict[str, Any],
        *,
        timeout_ms: Optional[int] = None,
        allow_degraded_fallback: bool = False,
    ) -> list[dict[str, Any]]:
        start = time.perf_counter()
        try:
            snapshot = await self._policy(
                tenant_id, "admit", cost=self.rate_limiter.take(tenant_id)
            )
            try:
                rows = await self._query(
                    sql, params, timeout_ms or self.sync_timeout_ms
                )
            except Exception as exc:
                await self._policy(tenant_id, "failure")
                raise ServiceUnavailableError("Shared storage unavailable") from exc
            if snapshot.lease:
                await self._policy(tenant_id, "recovered", lease=snapshot.lease)
        except ServiceUnavailableError:
            if (
                allow_degraded_fallback
                and sql.lstrip().upper().startswith("SELECT ")
                and os.getenv("ALLOW_DEGRADED_FALLBACK", "false").lower() == "true"
            ):
                self._snapshot.set((tenant_id, CircuitSnapshot(CircuitState.OPEN)))
                logger.warning("Degraded read for {}", self.feature_id)
                return []
            raise
        self.otel_buffer.emit(
            f"surreal.{self.table_name}.query",
            {"tenant_id": tenant_id, "feature_id": self.feature_id},
            duration_ms=(time.perf_counter() - start) * 1000,
        )
        return rows

    @staticmethod
    def _record(row: dict[str, Any]) -> PersistedFeatureRecord:
        return PersistedFeatureRecord.model_validate({**row, "id": row["run_id"]})

    async def get_by_idempotency_key(
        self, tenant_id: str, idempotency_key: str
    ) -> Optional[PersistedFeatureRecord]:
        rows = await self._execute_query(
            tenant_id,
            f"SELECT * FROM {self.table_name} "
            "WHERE tenant_id = $tenant_id AND idempotency_key = $idempotency_key "
            "AND deleted_at = NONE LIMIT 1",
            {"tenant_id": tenant_id, "idempotency_key": idempotency_key},
        )
        return self._record(rows[0]) if rows else None

    async def get_by_id(
        self, tenant_id: str, run_id: str
    ) -> Optional[PersistedFeatureRecord]:
        rows = await self._execute_query(
            tenant_id,
            f"SELECT * FROM {self.table_name} "
            "WHERE run_id = $run_id AND tenant_id = $tenant_id "
            "AND deleted_at = NONE LIMIT 1",
            {"run_id": run_id, "tenant_id": tenant_id},
        )
        return self._record(rows[0]) if rows else None

    async def list_by_tenant(
        self,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        *,
        status: Optional[str] = None,
        allow_degraded_fallback: bool = False,
    ) -> list[PersistedFeatureRecord]:
        if limit < 1 or limit > 200 or offset < 0:
            raise InvalidInputError("Invalid page bounds")
        if status:
            rows = await self._execute_query(
                tenant_id,
                f"SELECT * FROM {self.table_name} "
                "WHERE tenant_id = $tenant_id AND status = $status AND deleted_at = NONE "
                "ORDER BY created_at DESC LIMIT $limit START $offset",
                {
                    "tenant_id": tenant_id,
                    "status": status.strip().lower(),
                    "limit": limit,
                    "offset": offset,
                },
                allow_degraded_fallback=allow_degraded_fallback,
            )
        else:
            rows = await self._execute_query(
                tenant_id,
                f"SELECT * FROM {self.table_name} "
                "WHERE tenant_id = $tenant_id AND deleted_at = NONE "
                "ORDER BY created_at DESC LIMIT $limit START $offset",
                {"tenant_id": tenant_id, "limit": limit, "offset": offset},
                allow_degraded_fallback=allow_degraded_fallback,
            )
        return [self._record(r) for r in rows]

    async def count_by_tenant(
        self,
        tenant_id: str,
        *,
        status: Optional[str] = None,
    ) -> int:
        if status:
            rows = await self._execute_query(
                tenant_id,
                f"SELECT count() AS total FROM {self.table_name} "
                "WHERE tenant_id = $tenant_id AND status = $status AND deleted_at = NONE GROUP ALL",
                {"tenant_id": tenant_id, "status": status.strip().lower()},
                allow_degraded_fallback=True,
            )
        else:
            rows = await self._execute_query(
                tenant_id,
                f"SELECT count() AS total FROM {self.table_name} "
                "WHERE tenant_id = $tenant_id AND deleted_at = NONE GROUP ALL",
                {"tenant_id": tenant_id},
                allow_degraded_fallback=True,
            )
        if rows and isinstance(rows[0].get("total"), (int, float)):
            return int(rows[0]["total"])
        return 0

    async def create(
        self, record: PersistedFeatureRecord, *, usage_units: int | None = None
    ) -> PersistedFeatureRecord:
        """The unique index serializes replays, including concurrent creators."""
        if (
            not record.id.strip()
            or not record.idempotency_key.strip()
            or record.deleted_at is not None
        ):
            raise InvalidInputError("Invalid new record")
        data = record.model_dump(exclude={"id", "deleted_at"})
        data["run_id"] = record.id
        params: dict[str, Any] = {"data": data}
        sql = f"INSERT IGNORE INTO {self.table_name} $data"
        if usage_units is not None:
            params["usage"] = self._entry(
                record.tenant_id, record.id, usage_units, record.idempotency_key
            )
            sql = (
                "BEGIN; LET $rows = (" + sql + "); "
                "IF array::len($rows)>0 { CREATE prod_usage_ledger CONTENT $usage; }; "
                "RETURN $rows; COMMIT;"
            )
        rows = await self._execute_query(record.tenant_id, sql, params)
        if rows:
            return self._record(rows[0])
        prior = await self.get_by_idempotency_key(
            record.tenant_id, record.idempotency_key
        )
        if not prior or prior.request_fingerprint != record.request_fingerprint:
            raise ConflictError("Conflicting or retired idempotency key or run ID")
        if usage_units is not None:
            # A retry can have a newly generated run ID. Only the winning
            # transaction may bind the charge, never backfill it on replay.
            usage = await self._usage_for_key(record.tenant_id, record.idempotency_key)
            if (
                not usage
                or usage["run_id"] != prior.id
                or usage["units"] != usage_units
            ):
                raise ConflictError("Replay does not match the original charge")
        return prior

    async def update_with_optimistic_lock(
        self,
        *,
        tenant_id: str,
        run_id: str,
        expected_version: int,
        status: str,
        payload_json: str,
        audit_checksum: str,
    ) -> PersistedFeatureRecord:
        existing = await self.get_by_id(tenant_id, run_id)
        if existing is None:
            raise NotFoundError(f"Record '{run_id}' not found.")
        if existing.version != expected_version:
            raise ConflictError(
                f"Optimistic lock conflict on '{run_id}': "
                f"expected version {expected_version}, found {existing.version}."
            )
        next_version = existing.version + 1
        updated_at = utc_now_iso()
        rows = await self._execute_query(
            tenant_id,
            f"UPDATE {self.table_name} SET "
            "status = $status, payload_json = $payload_json, "
            "audit_checksum = $audit_checksum, version = $next_version, "
            "updated_at = $updated_at "
            "WHERE run_id = $run_id AND tenant_id = $tenant_id "
            "AND version = $expected_version AND deleted_at = NONE RETURN AFTER",
            {
                "run_id": run_id,
                "tenant_id": tenant_id,
                "expected_version": expected_version,
                "next_version": next_version,
                "status": status,
                "payload_json": payload_json,
                "audit_checksum": audit_checksum,
                "updated_at": updated_at,
            },
        )
        if not rows:
            raise ConflictError(
                f"Concurrent update conflict on '{run_id}' at version {expected_version}."
            )
        return self._record(rows[0])

    async def soft_delete_cascade(
        self,
        tenant_id: str,
        run_id: str,
        *,
        child_tables: Sequence[str] = (),
    ) -> bool:
        """Soft-delete target record (and optional child tables); NEVER refunds `prod_usage_ledger`."""
        if any(
            not _SAFE_TABLE_RE.fullmatch(table) or table.startswith("prod_")
            for table in child_tables
        ):
            raise InvalidInputError("Invalid child table")
        sql = (
            f"UPDATE {self.table_name} SET deleted_at=$now, updated_at=$now, version += 1 "
            "WHERE run_id=$run AND tenant_id=$tenant AND deleted_at=NONE RETURN AFTER"
        )
        if child_tables:
            cascade = " ".join(
                f"UPDATE {table} SET deleted_at=$now WHERE parent_run_id=$run AND tenant_id=$tenant AND deleted_at=NONE;"
                for table in child_tables
            )
            sql = (
                "BEGIN; LET $rows=("
                + sql
                + "); IF array::len($rows)>0 { "
                + cascade
                + " }; RETURN $rows; COMMIT;"
            )
        rows = await self._execute_query(
            tenant_id, sql, {"run": run_id, "tenant": tenant_id, "now": utc_now_iso()}
        )
        if not rows:
            raise NotFoundError("Record not found or already deleted")
        return True

    def _entry(
        self, tenant_id: str, run_id: str, units: int, idempotency_key: str
    ) -> dict[str, Any]:
        if (
            type(units) is not int
            or units <= 0
            or not run_id.strip()
            or not idempotency_key.strip()
        ):
            raise InvalidInputError(
                "A positive quantity and valid usage identifiers are required"
            )
        return {
            "tenant_id": tenant_id,
            "feature_id": self.feature_id,
            "run_id": run_id,
            "units": units,
            "idempotency_key": idempotency_key,
            "recorded_at": utc_now_iso(),
        }

    async def _usage_for_key(
        self, tenant_id: str, idempotency_key: str
    ) -> dict[str, Any] | None:
        rows = await self._execute_query(
            tenant_id,
            "SELECT * FROM prod_usage_ledger WHERE tenant_id=$tenant_id "
            "AND feature_id=$feature_id AND idempotency_key=$idempotency_key LIMIT 1",
            {
                "tenant_id": tenant_id,
                "feature_id": self.feature_id,
                "idempotency_key": idempotency_key,
            },
        )
        return rows[0] if rows else None

    async def record_immutable_usage(
        self, *, tenant_id: str, run_id: str, units: int, idempotency_key: str
    ) -> dict[str, Any]:
        entry = self._entry(tenant_id, run_id, units, idempotency_key)
        rows = await self._execute_query(
            tenant_id, "INSERT IGNORE INTO prod_usage_ledger $entry", {"entry": entry}
        )
        saved = (
            rows[0] if rows else await self._usage_for_key(tenant_id, idempotency_key)
        )
        if not saved:
            raise ServiceUnavailableError("Usage entry was not persisted")
        if saved["run_id"] != run_id or saved["units"] != units:
            raise ConflictError(
                "Usage key already bound to a different run or quantity"
            )
        return saved
