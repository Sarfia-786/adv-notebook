#!/usr/bin/env bash
set -euo pipefail

REPO="${REPO:-Sarfia-786/adv-notebook}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GUIDE_FILE="${SCRIPT_DIR}/standing-guide-issue.md"
ISSUE_TITLE="Standing Engineering Governance & Verification Guide"

if ! command -v gh >/dev/null 2>&1; then
  echo "Error: GitHub CLI (gh) is required but not installed." >&2
  exit 1
fi

if [[ ! -f "${GUIDE_FILE}" ]]; then
  echo "Error: Guide file not found at ${GUIDE_FILE}" >&2
  exit 1
fi

echo "Validating GitHub CLI authentication..."
gh auth status >/dev/null

echo "Checking for existing standing guide issue on ${REPO}..."
EXISTING_NUMBER="$(
  gh issue list \
    --repo "${REPO}" \
    --state open \
    --search "\"${ISSUE_TITLE}\" in:title" \
    --json number,title \
    --jq ".[] | select(.title == \"${ISSUE_TITLE}\") | .number" \
    | head -n 1 || true
)"

if [[ -n "${EXISTING_NUMBER}" ]]; then
  echo "Updating existing issue #${EXISTING_NUMBER} on ${REPO}..."
  gh issue edit "${EXISTING_NUMBER}" \
    --repo "${REPO}" \
    --title "${ISSUE_TITLE}" \
    --body-file "${GUIDE_FILE}"
  ISSUE_NUMBER="${EXISTING_NUMBER}"
else
  echo "Creating standing guide issue on ${REPO}..."
  ISSUE_URL="$(
    gh issue create \
      --repo "${REPO}" \
      --title "${ISSUE_TITLE}" \
      --body-file "${GUIDE_FILE}"
  )"
  ISSUE_NUMBER="${ISSUE_URL##*/}"
  echo "Created issue #${ISSUE_NUMBER}: ${ISSUE_URL}"
fi

echo "Pinning issue #${ISSUE_NUMBER} on ${REPO}..."
gh issue pin "${ISSUE_NUMBER}" --repo "${REPO}"
echo "Standing engineering governance guide is published and pinned as #${ISSUE_NUMBER} on ${REPO}."
