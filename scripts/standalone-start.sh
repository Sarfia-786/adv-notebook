#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export UV_CACHE_DIR="${UV_CACHE_DIR:-$PWD/.cache/uv}"
export npm_config_cache="${npm_config_cache:-$PWD/.cache/npm}"
mkdir -p .runtime
if [[ ! -f .env ]]; then
    umask 077
    python3 - <<'PY'
from pathlib import Path
import secrets
Path('.env').write_text(
    'SURREAL_URL=ws://127.0.0.1:18000/rpc\n'
    'SURREAL_USER=root\nSURREAL_PASSWORD=root\n'
    'SURREAL_NAMESPACE=adv_notebook\nSURREAL_DATABASE=adv_notebook\n'
    f'OPEN_NOTEBOOK_ENCRYPTION_KEY={secrets.token_urlsafe(48)}\n'
    'API_HOST=127.0.0.1\nAPI_PORT=5055\nAPI_RELOAD=false\n'
)
PY
fi
# Keep existing user configuration. The host workflow expects its database on 18000.
docker compose up -d surrealdb
for attempt in $(seq 1 60); do
    if curl -fsS http://127.0.0.1:18000/health >/dev/null; then break; fi
    sleep 1
done
curl -fsS http://127.0.0.1:18000/health >/dev/null
start_process() {
    local name="$1"
    shift
    local pid_file=".runtime/$name.pid"
    if [[ -f "$pid_file" && -f ".runtime/$name.started" ]] &&
        kill -0 "$(cat "$pid_file")" 2>/dev/null &&
        [[ "$(ps -p "$(cat "$pid_file")" -o lstart=)" == "$(cat ".runtime/$name.started")" ]]; then
        return
    fi
    nohup "$@" >".runtime/$name.log" 2>&1 &
    local process_id="$!"
    echo "$process_id" >"$pid_file"
    ps -p "$process_id" -o lstart= >".runtime/$name.started"
}
start_process api uv run --frozen --env-file .env run_api.py
for attempt in $(seq 1 90); do
    if curl -fsS http://127.0.0.1:5055/health >/dev/null; then break; fi
    sleep 1
done
curl -fsS http://127.0.0.1:5055/health
start_process worker uv run --frozen --env-file .env surreal-commands-worker --import-modules commands --max-tasks 5
start_process frontend env PORT=8080 HOSTNAME=127.0.0.1 INTERNAL_API_URL=http://127.0.0.1:5055 npm --prefix frontend start
for attempt in $(seq 1 60); do
    if curl -fsS http://localhost:8080/api/config >.runtime/config.json; then break; fi
    sleep 1
done
python3 - <<'PY'
import json
from pathlib import Path
config=json.loads(Path('.runtime/config.json').read_text())
assert config['dbStatus']=='online', config
print('Adv Notebook database is online')
PY
kill -0 "$(cat .runtime/worker.pid)"
curl -fLsS http://localhost:8080/ | python3 -c 'import sys; html=sys.stdin.read(); assert "Adv Notebook" in html; print("Adv Notebook is ready at http://localhost:8080")'
