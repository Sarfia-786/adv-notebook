# Engineering Verification Standard

This document defines the mandatory local and CI verification baseline, the 4-layer 100% production completion checklist, and tracker safety rules for `Sarfia-786/adv-notebook`.

## 1. Local & CI Baseline Commands

Every pull request targeting `main` or `prod/foundation-80pr` must pass all baseline lint, format, type-check, test, and PR-evidence gates before merge:

```bash
# 1. Python static lint
ruff check .

# 2. Python formatting check
ruff format --check

# 3. Static type checking
python -m mypy .

# 4. PR-evidence gate unit tests
node --test scripts/ci/verify-pr-evidence.test.mjs

# 5. Structured pytest execution (emits JSON report for evidence verification)
python -m scripts.ci.run_pytest_json --report /tmp/unit.json tests/test_auth_guard.py tests/test_prod_kernel.py tests/test_typed_exceptions_reach_handlers.py

# 6. PR evidence & policy gate verification (set PR_NUMBER to the reviewed PR)
gh pr view "$PR_NUMBER" --json body --jq .body > /tmp/pr-body.md
gh pr diff "$PR_NUMBER" > /tmp/pr.diff
node scripts/ci/verify-pr-evidence.mjs \
  --pr-body /tmp/pr-body.md \
  --diff /tmp/pr.diff \
  --test-report /tmp/unit.json
```

> **Rule:** Never report a check as passing unless you executed the exact command above against the final commit and observed a zero exit code.

---

### Reproduce the live gate locally

From the repository root, install Docker, uv and Node 22.22.2 or newer in the 22.x line. The frontend test environment also supports Node 24.15+ on 24.x and Node 26+. Use free loopback ports 15055 and 13001. Run the following commands.

```bash
uv sync --frozen
npm ci --prefix frontend
uv run playwright install --with-deps chromium
scripts/ci/verify-foundation.sh
```

Set `CHROMIUM_PATH` to use a local Chromium installation. The script starts a disposable RocksDB-backed SurrealDB on a random loopback port, matching the Compose storage engine, runs migrations 1–45 up/down/up, verifies isolation, conflicts, usage, outages and revocation, then runs a production browser sign-in test. Admission requires transactional write conflict detection across clients. Use the durable RocksDB configuration in Compose. The in-memory development engine exhibited lost concurrent updates in the two-token test. The script replaces the local build in `frontend/.next` and stops the services it started. Run the script against a clean checkout. Run `uv run pytest tests/` and the frontend coverage and lint commands separately.

### Studio deployment

Take a backup before deploying. Upgrade from main at migration 28 or start with a fresh namespace. Run one API instance until startup reports version 45 before scaling workers. These are pre-release migrations. A database created by the earlier unmerged Foundation preview needs a fresh namespace or an explicit export, ID mapping and audited import. Restore a snapshot to roll back a populated system. Down migrations remove the corresponding tables.

Use a unique `OPEN_NOTEBOOK_ENCRYPTION_KEY` and explicit `CORS_ORIGINS`. Rotate via `OPEN_NOTEBOOK_ENCRYPTION_KEY_PREVIOUS` for the existing session lifetime, then remove the old key. Provision a `prod_tenant_membership` and an independently generated high-entropy API key. Store only its SHA-256 lookup digest under `prod_api_key` with the matching tenant and actor and minimum roles. Revoke the row or await `revoke_session_jti` for a signed session. No credentials belong in a URL. Open `/prod-studio` and connect. A clean Foundation installation has no optional modules.

Leave `ALLOW_DEGRADED_FALLBACK=false` in production. Use `create(record, usage_units=units)` to commit charges and records together. Check the saved run before redispatching any external operation. The [storage decision](../7-DEVELOPMENT/decisions/ADR-015-studio-state.md) describes the shared limits.

When retrying a paid operation, reuse the same tenant, feature, key, request fingerprint and quantity. A generated run ID may differ. The original run wins and the ledger stays unchanged. A missing or mismatched charge causes a conflict. Reconcile the saved state before retrying any operation with an uncertain commit outcome. A malformed admission decision makes strict reads and writes unavailable. Check database health before retrying. These changes require no new migration or environment variable.

## 2. 4-Layer 100% Production Completion Checklist

A production feature or v2 endpoint is not complete until all four layers are implemented, wired end-to-end, and backed by regression tests.

### Layer 1 — Persistence & Schema Integrity
- Normalized SurrealDB `SCHEMAFULL` migrations added under `open_notebook/database/migrations/` (defining explicit tables, typed fields, indexes, and constraints).
- Live async SurrealDB repositories backing all reads and writes.
- **Zero** volatile in-memory `Map` / `dict` runtime adapters inside production routes.

### Layer 2 — Domain Logic, Cryptography & Consistency Invariants
- **Real cryptography only:** `HMAC-SHA256`, `AES-256-GCM`, `SHA-256`, `hmac.compare_digest`, and `Ed25519`. **Zero** FNV-1a, MD5, or hardcoded signing secrets.
- **Strict per-tenant isolation:** Every query, mutation, and lookup scopes strictly by the authenticated tenant context; cross-tenant access returns `403`/`404` without leaking resource existence.
- **`Idempotency-Key` deduplication:** Mutating endpoints honor `Idempotency-Key` with durable persistence so retries return the original outcome without duplicate side effects.
- **Optimistic locking:** Concurrent updates enforce `expected_version` and return HTTP `409 Conflict` on version mismatch.
- **Immutable `prod_usage_ledger`:** Usage ledger entries are append-only; `DELETE` operations on resources **never** refund or delete ledger records.
- **Cascading deletes:** Deleting parent entities cleanly removes or archives dependent child records according to schema invariants (while preserving immutable audit/usage ledgers).
- **Server-measured latency:** Latency metrics are computed server-side using monotonic clocks rather than trusting client-supplied timings.
- **Kahn's DAG cycle checks:** Any graph/workflow dependency mutation validates acyclicity via Kahn's algorithm before persisting.
- **CloudEvents 1.0 / SSE streaming:** Event emission conforms to CloudEvents 1.0 envelopes and supports live Server-Sent Events (SSE) streaming where applicable.

### Layer 3 — Fail-Closed Auth Guard & API Surface
- **Centralized fail-closed `api/auth_guard.py`:**
  - Authenticates requests via real SurrealDB `prod_api_key` `SHA-256` hash lookup + `prod_tenant_membership` verification, OR an `HMAC-SHA256`-verified Bearer/session token signed with a validated `OPEN_NOTEBOOK_ENCRYPTION_KEY` (rejecting unset or default placeholder keys).
  - **Zero trust** in raw spoofable client headers (`x-tenant-id`, `x-actor-id`, `x-actor-roles`, `x-actor-permissions`) as authentication or authorization credentials.
- **Dedicated FastAPI routers:** 1 dedicated, Pydantic-v2-validated FastAPI router per feature plus its exact roadmap slug alias.
- **Response cache hygiene:** Sensitive/authenticated responses set `Cache-Control: no-store`.

### Layer 4 — Mounted UI & Positive/Negative Regression Suite
- **Mounted interactive UI:** Feature is mounted and interactive in the Next.js App Router CRUD studio page at `frontend/src/app/(dashboard)/prod-studio/page.tsx`.
- **Comprehensive regression tests:** Covers both positive flows (CRUD, idempotency replay, optimistic lock success, SSE/CloudEvents) and negative/security flows (unauthenticated `401`, wrong tenant `403`/`404`, spoofed identity headers rejected, stale `expected_version` `409`, cycle rejection, default signing key fail-closed, `DELETE` does not refund `prod_usage_ledger`).

---

## 3. Master Tracker Safety Rule

Issues `#4` and `#5` are long-lived master tracking issues. Auto-closing them breaks roadmap tracking and sprint automation.

- **NEVER** write `Closes #4`, `Fixes #4`, `Resolves #4`, `Closes #5`, `Fixes #5`, or `Resolves #5` (case-insensitive) in any commit message, PR title, or PR body.
- **ALWAYS** reference master trackers using non-closing links:
  - `Part of #4 (<scope or milestone>)`
  - `Part of #5 (<scope or milestone>)`

This invariant is enforced automatically in CI by `scripts/ci/verify-pr-evidence.mjs`.
