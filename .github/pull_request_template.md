<!--
Draft PR Note:
If this work is still in progress or any item in the 4-layer checklist / verification commands below is incomplete, open this PR as a **Draft PR** until all evidence and checks are green.
-->

## Tracker Reference

> **Master Tracker Safety Rule:** NEVER use `Closes #4`, `Fixes #4`, `Closes #5`, or `Fixes #5`. Always use a non-closing reference (`Part of #4 (...)` or `Part of #5 (...)`).

- `Part of #<4 or 5> (<feature or slice description>)`

## Summary

<!-- Briefly describe what changed and why. -->

## Acceptance Evidence

| Requirement / Layer | Implementation File(s) | Verification Test(s) | Status |
| :--- | :--- | :--- | :--- |
| Layer 1: SurrealDB `SCHEMAFULL` migration + async repo | `open_notebook/database/migrations/...` | `tests/...` | Pending / Verified |
| Layer 2: Real crypto, tenant isolation, idempotency, locking, ledger, DAG/SSE | `open_notebook/...` | `tests/...` | Pending / Verified |
| Layer 3: Fail-closed `api/auth_guard.py`, Pydantic v2 router + slug alias, `no-store` | `api/...` | `tests/...` | Pending / Verified |
| Layer 4: Mounted UI (`prod-studio/page.tsx`) + positive/negative tests | `frontend/src/app/(dashboard)/prod-studio/page.tsx` | `tests/...` | Pending / Verified |

## Before-Fix / Negative-Case Proof

<!--
Document the concrete failure mode or negative security/invariant cases verified by automated tests:
- Unauthenticated request returns 401
- Cross-tenant access returns 403/404
- Spoofed x-tenant-id / x-actor-id / x-actor-roles / x-actor-permissions headers rejected
- Stale expected_version returns 409
- DELETE does not refund prod_usage_ledger
- Default/unset OPEN_NOTEBOOK_ENCRYPTION_KEY fails closed
-->

## Exact Commands & Results

```bash
ruff check .
# Output / exit code:

ruff format --check
# Output / exit code:

python -m mypy .
# Output / exit code:

node --test scripts/ci/verify-pr-evidence.test.mjs
# Output / exit code:

python scripts/ci/run_pytest_json.py
# Output / exit code:

node scripts/ci/verify-pr-evidence.mjs --pr-body <pr-body.md> --diff <pr.diff> --test-report <pytest-report.json>
# Output / exit code:
```

## Verification Checklist

- [ ] Tracker reference uses `Part of #4` / `Part of #5` (never `Closes` / `Fixes` on master trackers).
- [ ] Layer 1: Normalized SurrealDB `SCHEMAFULL` migrations and live async repositories (zero volatile in-memory Map/dict runtime adapters in production routes).
- [ ] Layer 2: Real cryptography (`HMAC-SHA256`, `AES-256-GCM`, `SHA-256`, `hmac.compare_digest`, `Ed25519` — zero FNV-1a/MD5/hardcoded signing secrets).
- [ ] Layer 2: Strict per-tenant isolation, `Idempotency-Key` deduplication, optimistic locking (`expected_version` -> `409`), immutable `prod_usage_ledger` (DELETE never refunds), cascading deletes, server-measured latency, and Kahn's DAG cycle / CloudEvents 1.0 checks where applicable.
- [ ] Layer 3: Centralized fail-closed `api/auth_guard.py` enforced (zero trust in raw `x-tenant-id` / `x-actor-id` / `x-actor-roles` / `x-actor-permissions` headers), dedicated Pydantic-v2 FastAPI router + exact roadmap slug alias, and `Cache-Control: no-store`.
- [ ] Layer 4: Mounted interactive UI in `frontend/src/app/(dashboard)/prod-studio/page.tsx` and comprehensive positive + negative regression tests added.
- [ ] All baseline lint, format, mypy, `node --test`, pytest JSON, and `verify-pr-evidence.mjs` commands executed cleanly on the final commit.
- [ ] If any checklist item above is incomplete, this PR is marked as a **Draft PR**.
