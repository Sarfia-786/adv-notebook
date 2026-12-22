#!/usr/bin/env bash
# Exercise the production API and web build against a disposable SurrealDB.
set -euo pipefail
cd "$(dirname "$0")/../.."
export SURREAL_USER=root SURREAL_NAMESPACE=ci SURREAL_DATABASE=browser
export SURREAL_PASSWORD OPEN_NOTEBOOK_ENCRYPTION_KEY
SURREAL_PASSWORD=$(openssl rand -hex 24)
OPEN_NOTEBOOK_ENCRYPTION_KEY=$(openssl rand -hex 32)
export OPEN_NOTEBOOK_PASSWORD='' ALLOW_DEGRADED_FALLBACK=false
export INTERNAL_API_URL=http://127.0.0.1:15055 API_URL=/api
export CORS_ORIGINS=http://127.0.0.1:13001 NEXT_TELEMETRY_DISABLED=1
export PYTHONPATH=.
database=$(docker run --rm --detach --publish 127.0.0.1::8000 \
  surrealdb/surrealdb@sha256:e5d7387e3727bbe2f7cd6d869e48cd34777272258572ead37c9656b25f745723 \
  start --user "$SURREAL_USER" --pass "$SURREAL_PASSWORD" rocksdb:/tmp/foundation.db)
cleanup() {
  if [[ -n ${web_pid:-} ]]; then kill "$web_pid" || true; fi
  if [[ -n ${api_pid:-} ]]; then kill "$api_pid" || true; fi
  docker stop "$database" >/dev/null
}
trap cleanup EXIT
address=$(docker port "$database" 8000/tcp)
export SURREAL_URL="ws://$address/rpc"
ready() {
  curl --fail --silent --show-error --retry 60 --retry-delay 1 --retry-all-errors --max-time 5 "$1" >/dev/null
}
ready "http://$address/health"
uv run --frozen python -m scripts.ci.run_pytest_json \
  --report "${RUNNER_TEMP:-/tmp}/foundation-report.json" integration/test_foundation.py
node scripts/ci/verify-pr-evidence.mjs --test-report "${RUNNER_TEMP:-/tmp}/foundation-report.json"

.venv/bin/python -m uvicorn api.main:app --host 127.0.0.1 --port 15055 &
api_pid=$!
(
  cd frontend
  npm run build
  cp -r public .next/standalone/
  cp -r .next/static .next/standalone/.next/
)
ready "$INTERNAL_API_URL/health"
HOSTNAME=127.0.0.1 PORT=13001 node frontend/.next/standalone/server.js &
web_pid=$!
ready "http://127.0.0.1:13001/config"
uv run --frozen python -m pytest -q integration/test_studio_browser.py
