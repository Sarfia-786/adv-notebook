#!/usr/bin/env bash
set -euo pipefail

REPO="${REPO:-Sarfia-786/adv-notebook}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RULESET_FILE="${SCRIPT_DIR}/main-rules.json"
RULESET_NAME="Protect main"

if ! command -v gh >/dev/null 2>&1; then
  echo "Error: GitHub CLI (gh) is required but not installed." >&2
  exit 1
fi

if [[ ! -f "${RULESET_FILE}" ]]; then
  echo "Error: Ruleset file not found at ${RULESET_FILE}" >&2
  exit 1
fi

echo "Validating GitHub CLI authentication..."
gh auth status >/dev/null

echo "Checking existing rulesets on ${REPO}..."
EXISTING_ID="$(
  gh api "repos/${REPO}/rulesets" \
    --jq ".[] | select(.name == \"${RULESET_NAME}\") | .id" \
    | head -n 1 || true
)"

if [[ -n "${EXISTING_ID}" ]]; then
  echo "Updating existing ruleset '${RULESET_NAME}' (ID: ${EXISTING_ID}) on ${REPO}..."
  gh api \
    --method PUT \
    -H "Accept: application/vnd.github+json" \
    "repos/${REPO}/rulesets/${EXISTING_ID}" \
    --input "${RULESET_FILE}" >/dev/null
  echo "Successfully updated ruleset '${RULESET_NAME}' on ${REPO}."
else
  echo "Creating ruleset '${RULESET_NAME}' on ${REPO}..."
  gh api \
    --method POST \
    -H "Accept: application/vnd.github+json" \
    "repos/${REPO}/rulesets" \
    --input "${RULESET_FILE}" >/dev/null
  echo "Successfully created ruleset '${RULESET_NAME}' on ${REPO}."
fi
