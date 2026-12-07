#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# Stop only process trees recorded by standalone-start.sh.
python3 - <<'PY'
import os, signal, subprocess
from pathlib import Path
pairs=subprocess.check_output(['ps','-eo','pid=,ppid='],text=True).splitlines()
children={}
for line in pairs:
    pid,parent=map(int,line.split())
    children.setdefault(parent,[]).append(pid)
def stop(pid):
    for child in children.get(pid,[]): stop(child)
    try: os.kill(pid,signal.SIGTERM)
    except ProcessLookupError: pass
for path in Path('.runtime').glob('*.pid'):
    pid = int(path.read_text())
    started = path.with_suffix('.started')
    current = subprocess.run(['ps', '-p', str(pid), '-o', 'lstart='], capture_output=True, text=True)
    if started.exists() and current.returncode == 0 and current.stdout == started.read_text():
        stop(pid)
    path.unlink()
    started.unlink(missing_ok=True)
PY
docker compose stop surrealdb
