# marketplace-platform

Architecture, design documentation and local-development infrastructure for the parametric product quotation platform.

## Repositories (GitHub organization `computacion-grafica-2026-2s`)

| Repository | Purpose |
|---|---|
| [marketplace-platform](https://github.com/computacion-grafica-2026-2s/marketplace-platform) | This repo: docs, ADRs, Compose, env examples |
| [marketplace-backend](https://github.com/computacion-grafica-2026-2s/marketplace-backend) | FastAPI backend, database schema and migrations |
| [marketplace-frontend](https://github.com/computacion-grafica-2026-2s/marketplace-frontend) | Next.js frontend |
| [marketplace-cad-worker](https://github.com/computacion-grafica-2026-2s/marketplace-cad-worker) | CAD worker (mock now, Inventor later) |

Clone all four as siblings in one folder. See [`docs/phase4/01-repositories-and-operations.md`](docs/phase4/01-repositories-and-operations.md).

## Start here

- Source specification: [`parametric_marketplace_architecture_plan.md`](parametric_marketplace_architecture_plan.md)
- Design package index: [`docs/README.md`](docs/README.md)
- Open decisions and implementation backlog: [`docs/99-review-risks-roadmap.md`](docs/99-review-risks-roadmap.md)

All product data in the docs is placeholder data.

## Checks
CI (`.github/workflows/ci.yml`, on pull requests and pushes to `main`) runs the scripts in `scripts/`. Run them from the repository root.

| Check | Command | Needs |
|---|---|---|
| Relative links in `README.md` and `docs/**/*.md` (files and directories must exist, `#anchor` fragments are not checked) | `python3 scripts/check_links.py` | Python 3 |
| Mermaid blocks render (names the file and block on failure) | `bash scripts/check_mermaid.sh` (add `MERMAID_NO_SANDBOX=1` in containers or CI) | Node 20+, `npx`, headless Chromium (downloaded by puppeteer on first run) |
| `schema.sql` applies to an empty PostgreSQL 16 with `ON_ERROR_STOP`, 21 tables and 9 triggers | `PG_CONTAINER=<running postgres container> bash scripts/check_schema.sh`, or set `PGHOST`, `PGUSER`, `PGPASSWORD`, `PGDATABASE` and run it with `psql` on the PATH | Docker or a local PostgreSQL 16 |
| OpenAPI draft (3.0.3), CAD contract schemas (Draft 2020-12) and `examples.json` | `pip install -r scripts/requirements-ci.txt && python3 scripts/check_contracts.py` (use a virtualenv) | Python 3 |
| `docker compose config` with env files made from `*.example` (in a temp copy, nothing is written to the repo) | `bash scripts/check_compose.sh` | Docker CLI with the compose plugin (daemon not required) |
| No tracked `*.env` (only `*.env.example`) and no private key block | `bash scripts/check_hygiene.sh` | git |

Example for the schema check with a throwaway database:

```bash
docker run -d --name p1_pg -e POSTGRES_PASSWORD=pw postgres:16-alpine
sleep 15
PG_CONTAINER=p1_pg bash scripts/check_schema.sh
docker rm -f p1_pg
```
