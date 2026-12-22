import assert from "node:assert/strict";
import test from "node:test";
import {
  validateDiff,
  validatePrBody,
  validateTestReport,
} from "./verify-pr-evidence.mjs";

const VALID_PR_BODY = `
Part of #4 (R41-F01..R41-F05)

## Acceptance Evidence
| Requirement | Status | Evidence |
| --- | --- | --- |
| Auth guard | PASS | tests/test_auth_guard.py |

## Before-Fix / Negative-Case Proof
Reproduced 401 on spoofed-only x-tenant-id/x-actor-roles headers and 403 on cross-tenant access; verified fail-closed rejection after fix.

## Exact Commands & Results
- ruff check . -> 0 errors
- mypy . -> 0 errors
- pytest -> 24 passed, 0 failed, 0 skipped

## Checklist
- [x] Real DB persistence and migrations
- [x] Fail-closed auth guard wired
- [x] Positive and negative tests added
`;

test("validatePrBody accepts a complete PR body referencing Part of #4", () => {
  assert.deepEqual(validatePrBody(VALID_PR_BODY), []);
});

test("validatePrBody rejects auto-close keywords on master tracker #4 and #5", () => {
  const bad = VALID_PR_BODY.replace("Part of #4", "Closes #4");
  const errors = validatePrBody(bad);
  assert.ok(errors.some((e) => e.includes("master tracker")));
  const bad5 = VALID_PR_BODY.replace("Part of #4", "Fixes #5");
  assert.ok(validatePrBody(bad5).some((e) => e.includes("master tracker")));
});

test("validatePrBody rejects unchecked checklist items and missing sections", () => {
  const unchecked = VALID_PR_BODY.replace("- [x] Fail-closed", "- [ ] Fail-closed");
  assert.ok(validatePrBody(unchecked).some((e) => e.includes("unchecked")));
  assert.ok(validatePrBody("Just a summary").length >= 4);
});

test("validateDiff accepts clean production diff", () => {
  const clean = [
    "+++ b/api/routers/sample.py",
    "+import hashlib",
    "+digest = hashlib.sha256(b'ok').hexdigest()",
  ].join("\n");
  assert.deepEqual(validateDiff(clean), []);
});

test("validateDiff rejects skipped tests, continue-on-error, TODO, spoofable headers, and FNV-1a/MD5", () => {
  const badDiff = [
    "+++ b/tests/test_sample.py",
    "+@" + "pytest.mark.skip(reason='flaky')",
    "+++ b/.github/workflows/ci.yml",
    "+    continue-on-error: true",
    "+++ b/core/engine.py",
    "+# TODO: finish later",
    "+h = hashlib.md5(b'bad').hexdigest()",
    "+++ b/api/routers/r42.py",
    "+roles = request.headers.get('x-actor-roles')",
  ].join("\n");
  const errors = validateDiff(badDiff);
  assert.ok(errors.some((e) => e.includes("hidden-test-skip-or-only")));
  assert.ok(errors.some((e) => e.includes("continue-on-error-true")));
  assert.ok(errors.some((e) => e.includes("unresolved-todo-or-fixme")));
  assert.ok(errors.some((e) => e.includes("non-cryptographic-hash")));
  assert.ok(errors.some((e) => e.includes("spoofable-identity-or-role-header")));
});

test("validateTestReport accepts 100% passing report and rejects 0/failed/skipped", () => {
  assert.deepEqual(
    validateTestReport({ total: 12, passed: 12, failed: 0, skipped: 0, errors: 0 }),
    []
  );
  assert.ok(
    validateTestReport({ total: 0, passed: 0, failed: 0, skipped: 0 }).length > 0
  );
  assert.ok(
    validateTestReport({ total: 5, passed: 4, failed: 1, skipped: 0 }).length > 0
  );
  assert.ok(
    validateTestReport({ total: 5, passed: 4, failed: 0, skipped: 1 }).length > 0
  );
});
