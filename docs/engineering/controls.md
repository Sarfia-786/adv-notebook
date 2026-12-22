# Engineering Controls Inventory

This document catalogs all in-repository CI, policy, ownership, and runtime security controls for `Sarfia-786/adv-notebook`, together with the host-side activation commands required to enforce them on GitHub and local developer workstations.

---

## 1. In-Repo Controls Inventory

| Control Area | Artifact / Path | Enforcement Mechanism | What It Protects |
| :--- | :--- | :--- | :--- |
| **Runtime Auth Guard** | `api/auth_guard.py` | FastAPI dependency (fail-closed) | Requires verified SurrealDB `prod_api_key` (`SHA-256`) + `prod_tenant_membership` or `HMAC-SHA256` Bearer/session token signed with non-default `OPEN_NOTEBOOK_ENCRYPTION_KEY`; rejects raw identity/role headers. |
| **PR Evidence & Policy Gate** | `scripts/ci/verify-pr-evidence.mjs` | GitHub Actions CI + local CLI | Validates PR body sections, structured pytest JSON report, banned diff patterns (spoofed auth headers, FNV-1a/MD5, hardcoded secrets, volatile in-memory adapters), and blocks `Closes #4`/`Fixes #4`/`Closes #5`/`Fixes #5`. |
| **PR Gate Unit Tests** | `scripts/ci/verify-pr-evidence.test.mjs` | `node --test` in CI & locally | Prevents regressions in `verify-pr-evidence.mjs` parsing and negative-case blocking rules. |
| **Structured Test Runner** | `scripts/ci/run_pytest_json.py` | CI + local CLI | Executes `pytest` and writes machine-readable JSON evidence consumed by `verify-pr-evidence.mjs`. |
| **CI Workflows** | `.github/workflows/` | GitHub Actions | Runs `ruff check .`, `ruff format --check`, `python -m mypy .`, `node --test`, `run_pytest_json.py`, and `verify-pr-evidence.mjs` on PRs and `main`. |
| **Code Ownership** | `CODEOWNERS` | GitHub branch protection | Requires `@Sarfia-786` review for `.github/workflows/`, `scripts/ci/`, `ci/`, `docs/engineering/`, `api/auth_guard.py`, `AGENTS.md`, and `CONTRIBUTING.md`. |
| **PR Template** | `.github/pull_request_template.md` | GitHub PR UI | Standardizes tracker references (`Part of #4` / `Part of #5`), acceptance evidence tables, negative-case proof, exact command outputs, and the 8-item verification checklist. |
| **Verification Standard** | `docs/engineering/verification.md` | Engineering policy & PR review | Defines baseline commands, 4-layer 100% production completion checklist, and tracker safety rules. |
| **Incident Catalog** | `docs/engineering/incidents.md` | Engineering policy & regression reference | Tracks audited defects (`INC-001`–`INC-005`) and their permanent architectural/CI mitigations. |
| **Branch Protection Script** | `ci/protect-main.sh` | Host-side GitHub CLI (`gh`) script | Applies required status checks, CODEOWNERS review, and linear/protected `main` rules on `Sarfia-786/adv-notebook`. |
| **Standing Guide Installer** | `ci/install-standing-guide.sh` | Host-side setup script | Installs the repository's standing engineering guide/hooks into the local developer or agent workstation environment. |

---

## 2. Host-Side Activation Commands

In-repo scripts under `ci/` are versioned in Git but must be executed on an authenticated host machine (with `gh` CLI authenticated as a repository admin for branch protection).

### Apply `main` Branch Protection Rules

```bash
# Authenticate GitHub CLI if not already signed in
gh auth status

# Apply branch protection rules, required status checks, and CODEOWNERS enforcement on main
bash ci/protect-main.sh
```

### Install the Standing Engineering Guide

```bash
# Install standing engineering guide / local workflow configuration
bash ci/install-standing-guide.sh
```

---

## 3. Change Control

Any modification to `.github/workflows/`, `scripts/ci/`, `ci/`, `docs/engineering/`, `api/auth_guard.py`, `AGENTS.md`, or `CONTRIBUTING.md` requires explicit code-owner approval from `@Sarfia-786` per `CODEOWNERS` and must preserve all passing baseline checks documented in `docs/engineering/verification.md`.
