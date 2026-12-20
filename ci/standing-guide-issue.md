# Standing Engineering Governance & Verification Guide

This pinned issue serves as the standing engineering governance reference for `Sarfia-786/adv-notebook`. Every contributor and automated agent must comply with these standards before merging into `main`.

## 1. 4-Layer 100% Production Standard

All production changes must satisfy four verification layers with zero skipped gates:

1. **Layer 1 — Static Analysis & Code Quality**: Formatting, linting, type checks, and schema/config validation must pass cleanly with zero new warnings or bypasses.
2. **Layer 2 — Automated Unit & Integration Tests**: All affected API, worker, and frontend paths must have deterministic test coverage validating both happy paths and failure modes.
3. **Layer 3 — Security & Fail-Closed Auth Verification**: Authentication, authorization, and secret-handling paths must fail closed by default with explicit regression tests.
4. **Layer 4 — PR Evidence & CI Gate**: Every PR must include verifiable command output and evidence checked by `scripts/ci/verify-pr-evidence.mjs` and documented in `docs/engineering/verification.md`.

## 2. Fail-Closed Authentication Guard (`api/auth_guard.py`)

- All protected API routes must enforce authentication via `api/auth_guard.py`.
- The guard is strictly **fail-closed**: missing, malformed, expired, or unverifiable credentials—as well as misconfigured auth settings—must reject requests (`401`/`403`/`503`) rather than falling back to anonymous or permissive access.
- Bypassing auth checks in production code paths or weakening guard defaults is prohibited.

## 3. CI Verification Gate & Branch Protection

- **Required Status Check**: `Adv Notebook Verification Gate` (strict mode enabled; branch must be up to date with `main`).
- **PR Evidence Validation**: Pull requests must follow `.github/pull_request_template.md` and pass `scripts/ci/verify-pr-evidence.mjs` before merge.
- **Branch Ruleset (`main`)**: Managed via `ci/main-rules.json` and applied with `ci/protect-main.sh`—requiring pull requests, linear history, code owner approval, verified reviews on the latest push, and resolved review threads.
- **Full Verification Spec**: See `docs/engineering/verification.md`.

## 4. Master Tracker Linkage (`Part of #4` / `Part of #5`)

- Every issue and pull request must declare its parent master tracker in the body using `Part of #4` or `Part of #5` (as appropriate to the workstream).
- PRs missing a valid master-tracker reference or required verification evidence will fail the PR evidence gate.
