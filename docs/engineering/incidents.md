# Engineering Incident & Root-Cause Catalog

This catalog records concrete systemic defects audited in `Sarfia-786/adv-notebook` at base commit `f13087d` and the permanent architectural and CI controls preventing regression.

---

## INC-001: Optional `OPEN_NOTEBOOK_PASSWORD` Bypass in `api/auth.py`

- **Audit Baseline:** `f13087d` (`api/auth.py`, `PasswordAuthMiddleware.dispatch`, lines 36–38)
- **Root Cause:** `PasswordAuthMiddleware` is a dev-only single-password middleware that explicitly skips authentication (`if not self.password: return await call_next(request)`) whenever `OPEN_NOTEBOOK_PASSWORD` is unset. In multi-tenant production deployments, relying on this middleware fails open and provides neither tenant isolation nor per-actor authorization.
- **Permanent Remediation:**
  - All production v2 routes must enforce the centralized fail-closed `api/auth_guard.py` dependency.
  - Authentication requires either a real SurrealDB `prod_api_key` `SHA-256` lookup paired with `prod_tenant_membership` verification, or an `HMAC-SHA256`-verified Bearer/session token signed with a validated `OPEN_NOTEBOOK_ENCRYPTION_KEY`.
  - Missing credentials, inactive memberships, or misconfigured signing keys must fail closed (`401`/`403`/`503`).

---

## INC-002: Public Default `DEFAULT_ENCRYPTION_KEY` in `open_notebook/utils/encryption.py`

- **Audit Baseline:** `f13087d` (`open_notebook/utils/encryption.py`, line 31: `DEFAULT_ENCRYPTION_KEY = "change-me-to-a-secret-string"`)
- **Root Cause:** The repository ships a publicly known placeholder encryption key (`change-me-to-a-secret-string`) in example Compose configurations, and `_get_or_create_encryption_key()` accepts any non-empty string without rejecting the known public default. If reused for token signing or production credential encryption, any attacker can forge Bearer/session tokens or decrypt stored secrets.
- **Permanent Remediation:**
  - `api/auth_guard.py` validates `OPEN_NOTEBOOK_ENCRYPTION_KEY` fail-closed and explicitly rejects unset, empty, or default (`change-me-to-a-secret-string`) signing keys.
  - Negative regression tests verify that token signing and verification refuse to operate under unset or default placeholder keys.

---

## INC-003: Spoofable Raw Identity & Role Headers in API Handlers

- **Audit Baseline:** `f13087d` (systemic multi-tenant API hazard)
- **Root Cause:** Accepting raw client-supplied headers (`x-tenant-id`, `x-actor-id`, `x-actor-roles`, `x-actor-permissions`) as authoritative identity or permission inputs allows trivial horizontal and vertical privilege escalation by any caller who can send HTTP headers.
- **Permanent Remediation:**
  - Production API handlers are strictly prohibited from trusting `x-tenant-id`, `x-actor-id`, `x-actor-roles`, or `x-actor-permissions` as auth credentials.
  - All tenant, actor, role, and permission context must be derived exclusively from the verified principal returned by `api/auth_guard.py`.
  - Enforced automatically in CI by `scripts/ci/verify-pr-evidence.mjs` diff scanning and negative auth tests.

---

## INC-004: Non-Cryptographic Hashes & Volatile In-Memory Adapters in Production Routes

- **Audit Baseline:** `f13087d` (systemic persistence & cryptography hazard)
- **Root Cause:** Using non-cryptographic hashes (such as FNV-1a or MD5) for keys/tokens/integrity checks or storing production state in volatile in-memory `Map`/`dict` runtime adapters causes silent data loss on restart, broken multi-worker consistency, and cryptographic forgery risks.
- **Permanent Remediation:**
  - Production routes must use real cryptographic primitives (`HMAC-SHA256`, `AES-256-GCM`, `SHA-256`, `hmac.compare_digest`, `Ed25519`) and normalized SurrealDB `SCHEMAFULL` migrations (`open_notebook/database/migrations/`) with live async SurrealDB repositories.
  - Banned patterns (FNV-1a, MD5, hardcoded signing secrets, in-memory runtime adapters in production routes) are enforced by the CI verification gate (`scripts/ci/verify-pr-evidence.mjs`) and repository review.

---

## INC-005: Master Tracker Auto-Close Hazard (`Closes #4` / `Closes #5`)

- **Audit Baseline:** `f13087d` (GitHub workflow / PR metadata hazard)
- **Root Cause:** Using GitHub closing keywords (`Closes #4`, `Fixes #4`, `Closes #5`, `Fixes #5`) in a PR body automatically closes long-lived master roadmap issues when an individual slice PR merges, disrupting release tracking and downstream automation.
- **Permanent Remediation:**
  - PR bodies and commits must reference master trackers exclusively with non-closing phrases (`Part of #4 (...)` / `Part of #5 (...)`).
  - Enforced automatically by `scripts/ci/verify-pr-evidence.mjs` and documented in `.github/pull_request_template.md` and `docs/engineering/verification.md`.
