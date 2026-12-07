#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export UV_CACHE_DIR="${UV_CACHE_DIR:-$PWD/.cache/uv}"
export npm_config_cache="${npm_config_cache:-$PWD/.cache/npm}"
uv sync --frozen
uv run --frozen python scripts/cache-tokenizer.py
npm --prefix frontend ci --no-audit --no-fund
npm --prefix frontend run build
mkdir -p frontend/.next/standalone/.next/static
cp -a frontend/.next/static/. frontend/.next/standalone/.next/static/
mkdir -p frontend/.next/standalone/public
cp -a frontend/public/. frontend/.next/standalone/public/
