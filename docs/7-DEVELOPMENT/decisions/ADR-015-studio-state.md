# ADR-015 · Share Studio admission and storage in SurrealDB

**Status** Accepted

## Context

The optional Studio modules run behind more than one API process. A local retry cache, revocation list or token balance gives different answers after a restart. The self-hosted installation already runs SurrealDB v2.

## Decision

Use the same database for membership, API key metadata, session revocations, job state, usage and per-tenant/per-feature policy. Keep native SurrealDB IDs internal. Enforce unique scoped run and idempotency keys. Commit migration metadata with its DDL. A failed statement cancels the version advance.

Each worker submits a pending token cost on its first repository operation. The database clock drives refill, a five-failure window of 30 seconds and probe leases spaced by 15 seconds. Only a successful lease holder resets an open circuit. Request-local snapshots serve telemetry. The bounded per-worker OpenTelemetry buffer has no authorization or billing role.

Use the hosted credential guard on Studio routes independently of the self-hosted password. Check live membership and key scope on each request. Reject writes on unavailable storage, including when operators enable explicitly degraded reads.

## Alternatives considered

A separate Redis deployment can isolate the policy store from a database outage. It adds another required service, separate failure handling and backup configuration. A local dictionary cannot enforce a cross-worker budget.

## Consequences

Admission adds a database round trip. If the entire database is unreachable, requests return 503 and no worker can record a new failure until storage recovers. A provider operation needs its own durable dispatch intent and deduplication at the provider. A database transaction alone cannot roll back a remote charge. See #88 for integration ownership.
