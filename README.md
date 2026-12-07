# Adv Notebook

Adv Notebook is a self-hosted research assistant for sources, notes, search, chat, and podcasts. This standalone distribution includes the application and all five companion repositories under `vendor/`.

Based on [Open Notebook](https://github.com/lfnovo/open-notebook), upstream `main` commit `ef2ef536f0a22af363c03429333af699f0e643ca`. Upstream authorship and MIT licenses are preserved. Exact companion tags and commits are recorded in [vendor/MANIFEST.md](vendor/MANIFEST.md).

## Run from source

Requires Python 3.12, uv, Node.js 22.12 or newer, Docker Compose, and ffmpeg. PyPI and npm supply standard third-party dependencies. The five companion packages install directly from the editable paths in this repository, including transitive imports.

```bash
git clone https://github.com/Sarfia-786/adv-notebook.git
cd adv-notebook
bash scripts/standalone-install.sh
bash scripts/standalone-start.sh
```

Open http://localhost:8080. The startup script creates an ignored `.env` with a generated encryption key, starts SurrealDB on loopback port 18000, the API on loopback port 5055, the background worker, and the production frontend on loopback port 8080. Runtime logs and process IDs live in `.runtime/`. Existing `.env` files are preserved. For this host workflow, set `SURREAL_URL=ws://127.0.0.1:18000/rpc` and use the database credentials configured in Compose.

```bash
bash scripts/standalone-stop.sh
```

## Run with Docker Compose

Generate a private `.env` before saving provider credentials.

```bash
python3 -c 'import secrets; from pathlib import Path; p=Path(".env"); p.exists() or p.write_text("OPEN_NOTEBOOK_ENCRYPTION_KEY="+secrets.token_urlsafe(48)+"\n")'
docker compose up --build -d
```

The application image builds from this checkout, including `vendor/`. Open http://localhost:8080. User files persist in `notebook_data/` and database files in `surreal_data/`.

## Configure AI

Under **Manage → Models**, configure a provider credential and model assignments. AI generation and embeddings require a provider or a separately running local model. Docling and local Crawl4AI are optional runtime installs. Their ML models and browser downloads are excluded from Git.

The application retains the `open_notebook` Python module and `OPEN_NOTEBOOK_*` environment variable names for configuration compatibility. See [the environment reference](docs/5-CONFIGURATION/environment-reference.md) and [development documentation](docs/7-DEVELOPMENT/development-setup.md).

## Validation

```bash
uv run --frozen pytest tests/
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen python -m mypy .
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
```

## Attribution

Copyright and license notices remain in [LICENSE](LICENSE) and each companion's `LICENSE`. The companion source snapshots retain their own names and upstream attribution. This repository contains a single root commit, with no imported upstream Git history. Automatic dependency updates are disabled to preserve its single-branch layout; the upstream configuration is retained as `.github/dependabot.yml.disabled`.
