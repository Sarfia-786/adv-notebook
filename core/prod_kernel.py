"""Shared Production Kernel for Adv Notebook (`R41` Core-Unique features).

Provides:
- Live async SurrealDB state repository (`SurrealStateRepository`) wired directly to
  `open_notebook.database.repository.repo_query` with composite tenant scoping,
  optimistic locking (`expected_version` -> `ConflictError`), soft-delete cascade
  (`deleted_at`, preventing resurrection), filtered pagination + total count, and
  idempotent immutable `prod_usage_ledger` writes (DELETE never refunds consumed units).
- Per-tenant `degraded_tenants: set[str]`, per-tenant `SlidingWindowCircuitBreaker`
  (5 fails / 30s recovery / 15s live `/healthz` probe), and per-tenant
  `AdaptiveTokenBucket` rate limiter (429 `RateLimitError`, never retried).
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
import os
import random
import re
import time
import uuid
from collections import deque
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
    ExternalServiceError,
    InvalidInputError,
    NetworkError,
    NotFoundError,
    RateLimitError,
)

try:
    from opentelemetry import trace as _OTEL_TRACE  # type: ignore[import-not-found]
except Exception:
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


class SlidingWindowCircuitBreaker:
    """Per-tenant sliding-window circuit breaker (5 fails / 30s / 15s probe)."""

    def __init__(
        self,
        failure_threshold: int = CIRCUIT_FAILURE_THRESHOLD,
        recovery_timeout_seconds: float = CIRCUIT_RECOVERY_SECONDS,
        healthz_probe_interval_seconds: float = HEALTHZ_PROBE_INTERVAL_SECONDS,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self.healthz_probe_interval_seconds = healthz_probe_interval_seconds
        self._state = CircuitState.CLOSED
        self._failures: deque[float] = deque()
        self._opened_at: float = 0.0
        self._last_probe_at: float = 0.0

    @property
    def state(self) -> CircuitState:
        if (
            self._state == CircuitState.OPEN
            and (time.monotonic() - self._opened_at) >= self.recovery_timeout_seconds
        ):
            self._state = CircuitState.HALF_OPEN
        return self._state

    @property
    def failure_count(self) -> int:
        self._prune_window()
        return len(self._failures)

    def _prune_window(self) -> None:
        cutoff = time.monotonic() - self.recovery_timeout_seconds
        while self._failures and self._failures[0] < cutoff:
            self._failures.popleft()

    def allow_request(self) -> bool:
        return self.state in (CircuitState.CLOSED, CircuitState.HALF_OPEN)

    def allow_healthz_probe(self) -> bool:
        if self.state != CircuitState.OPEN:
            return True
        now = time.monotonic()
        if (now - self._last_probe_at) >= self.healthz_probe_interval_seconds:
            self._last_probe_at = now
            return True
        return False

    def record_success(self) -> None:
        self._failures.clear()
        self._state = CircuitState.CLOSED
        self._opened_at = 0.0

    def record_failure(self) -> None:
        now = time.monotonic()
        self._failures.append(now)
        self._prune_window()
        if (
            self._state == CircuitState.HALF_OPEN
            or len(self._failures) >= self.failure_threshold
        ):
            self._state = CircuitState.OPEN
            self._opened_at = now

    def reset(self) -> None:
        self._failures.clear()
        self._state = CircuitState.CLOSED
        self._opened_at = 0.0
        self._last_probe_at = 0.0


class AdaptiveTokenBucket:
    """Per-tenant token-bucket rate limiter enforcing 429 on exhaustion."""

    def __init__(self, capacity: float = 120.0, refill_per_sec: float = 60.0) -> None:
        self.capacity = capacity
        self.refill_per_sec = refill_per_sec
        self._buckets: dict[str, tuple[float, float]] = {}

    def consume(self, tenant_id: str, cost: float = 1.0) -> None:
        now = time.monotonic()
        tokens, last = self._buckets.get(tenant_id, (self.capacity, now))
        tokens = min(self.capacity, tokens + max(0.0, now - last) * self.refill_per_sec)
        if tokens < cost:
            self._buckets[tenant_id] = (tokens, now)
            raise RateLimitError(
                f"Rate limit exceeded for tenant '{tenant_id}'. Retry shortly."
            )
        self._buckets[tenant_id] = (tokens - cost, now)

    def reset(self) -> None:
        self._buckets.clear()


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
    """Live async SurrealDB repository with per-tenant circuit breaker & immutable usage ledger.

    Every CRUD operation calls `open_notebook.database.repository.repo_query` directly
    on the feature's `SCHEMAFULL` SurrealDB table. When SurrealDB is unreachable or the
    per-tenant circuit breaker is open, `[SES-2]` deterministic degraded fallback returns
    an empty degraded result only when `allow_degraded_fallback=True` is explicitly
    requested (never a silent volatile primary store).
    """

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
        self.degraded_tenants: set[str] = set()
        self._breakers: dict[str, SlidingWindowCircuitBreaker] = {}
        self.rate_limiter = AdaptiveTokenBucket()
        self.otel_buffer = OtelSpanRingBuffer()

    def breaker_for(self, tenant_id: str) -> SlidingWindowCircuitBreaker:
        if tenant_id not in self._breakers:
            self._breakers[tenant_id] = SlidingWindowCircuitBreaker()
        return self._breakers[tenant_id]

    async def probe_healthz(self, tenant_id: str) -> dict[str, Any]:
        """Run a real bounded `/healthz` SurrealDB probe respecting the 15s interval."""
        breaker = self.breaker_for(tenant_id)
        probed = False
        probe_latency_ms = 0.0
        if breaker.allow_healthz_probe():
            probed = True
            t0 = time.perf_counter()
            try:
                await asyncio.wait_for(
                    repo_query("RETURN 1", {}),
                    timeout=self.connect_timeout_ms / 1000.0,
                )
                probe_latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
                breaker.record_success()
                self.degraded_tenants.discard(tenant_id)
            except Exception:
                probe_latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
                breaker.record_failure()
                self.degraded_tenants.add(tenant_id)
        return {
            "tenant_id": tenant_id,
            "feature_id": self.feature_id,
            "table_name": self.table_name,
            "circuit_state": breaker.state.value,
            "degraded": tenant_id in self.degraded_tenants,
            "failure_count": breaker.failure_count,
            "probed": probed,
            "probe_latency_ms": probe_latency_ms,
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
        breaker = self.breaker_for(tenant_id)
        if not breaker.allow_request():
            self.degraded_tenants.add(tenant_id)
            if allow_degraded_fallback:
                return []
            raise ExternalServiceError(
                f"Circuit breaker OPEN for tenant '{tenant_id}' on {self.table_name}."
            )
        effective_timeout = (timeout_ms or self.sync_timeout_ms) / 1000.0
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                raw = await asyncio.wait_for(
                    repo_query(sql, params), timeout=effective_timeout
                )
                breaker.record_success()
                self.degraded_tenants.discard(tenant_id)
                self.otel_buffer.emit(
                    f"surreal.{self.table_name}.query",
                    {"tenant_id": tenant_id, "feature_id": self.feature_id},
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                )
                return _extract_rows(raw)
            except RateLimitError:
                raise
            except (
                asyncio.TimeoutError,
                TimeoutError,
                ConnectionError,
                OSError,
                DatabaseOperationError,
                NetworkError,
                ExternalServiceError,
            ) as exc:
                last_exc = exc
                breaker.record_failure()
                if attempt < self.max_retries and breaker.allow_request():
                    await asyncio.sleep(random.uniform(0.005, 0.02) * (attempt + 1))
                    continue
                self.degraded_tenants.add(tenant_id)
                if allow_degraded_fallback:
                    return []
                raise ExternalServiceError(
                    f"SurrealDB unavailable for {self.table_name}: {exc}"
                ) from exc
        self.degraded_tenants.add(tenant_id)
        if allow_degraded_fallback:
            return []
        raise ExternalServiceError(
            f"SurrealDB query exhausted retries: {last_exc}"
        ) from last_exc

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
        return PersistedFeatureRecord(**rows[0]) if rows else None

    async def get_by_id(
        self, tenant_id: str, run_id: str
    ) -> Optional[PersistedFeatureRecord]:
        rows = await self._execute_query(
            tenant_id,
            f"SELECT * FROM {self.table_name} "
            "WHERE id = $run_id AND tenant_id = $tenant_id "
            "AND deleted_at = NONE LIMIT 1",
            {"run_id": run_id, "tenant_id": tenant_id},
        )
        return PersistedFeatureRecord(**rows[0]) if rows else None

    async def list_by_tenant(
        self,
        tenant_id: str,
        limit: int = 50,
        offset: int = 0,
        *,
        status: Optional[str] = None,
        allow_degraded_fallback: bool = False,
    ) -> list[PersistedFeatureRecord]:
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
        return [PersistedFeatureRecord(**r) for r in rows]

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

    async def create(self, record: PersistedFeatureRecord) -> PersistedFeatureRecord:
        rows = await self._execute_query(
            record.tenant_id,
            f"CREATE {self.table_name} CONTENT $data",
            {"data": record.model_dump()},
        )
        return PersistedFeatureRecord(**rows[0]) if rows else record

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
            "WHERE id = $run_id AND tenant_id = $tenant_id "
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
        return PersistedFeatureRecord(**rows[0])

    async def soft_delete_cascade(
        self,
        tenant_id: str,
        run_id: str,
        *,
        child_tables: Sequence[str] = (),
    ) -> bool:
        """Soft-delete target record (and optional child tables); NEVER refunds `prod_usage_ledger`."""
        deleted_at = utc_now_iso()
        rows = await self._execute_query(
            tenant_id,
            f"UPDATE {self.table_name} SET deleted_at = $deleted_at, "
            "updated_at = $deleted_at "
            "WHERE id = $run_id AND tenant_id = $tenant_id "
            "AND deleted_at = NONE RETURN AFTER",
            {"run_id": run_id, "tenant_id": tenant_id, "deleted_at": deleted_at},
        )
        if not rows:
            raise NotFoundError(f"Record '{run_id}' not found or already deleted.")
        for child_table in child_tables:
            if not _SAFE_TABLE_RE.match(child_table):
                continue
            await self._execute_query(
                tenant_id,
                f"UPDATE {child_table} SET deleted_at = $deleted_at "
                "WHERE parent_run_id = $run_id AND tenant_id = $tenant_id "
                "AND deleted_at = NONE",
                {"run_id": run_id, "tenant_id": tenant_id, "deleted_at": deleted_at},
                allow_degraded_fallback=True,
            )
        return True

    async def record_immutable_usage(
        self,
        *,
        tenant_id: str,
        run_id: str,
        units: int,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Idempotent append-only usage ledger entry (never decremented or refunded on DELETE)."""
        existing = await self._execute_query(
            tenant_id,
            "SELECT * FROM prod_usage_ledger "
            "WHERE tenant_id = $tenant_id AND feature_id = $feature_id "
            "AND idempotency_key = $idempotency_key LIMIT 1",
            {
                "tenant_id": tenant_id,
                "feature_id": self.feature_id,
                "idempotency_key": idempotency_key,
            },
            allow_degraded_fallback=True,
        )
        if existing:
            return existing[0]
        entry = {
            "tenant_id": tenant_id,
            "feature_id": self.feature_id,
            "run_id": run_id,
            "units": max(1, int(units)),
            "idempotency_key": idempotency_key,
            "recorded_at": utc_now_iso(),
        }
        await self._execute_query(
            tenant_id,
            "CREATE prod_usage_ledger CONTENT $entry",
            {"entry": entry},
        )
        return entry
