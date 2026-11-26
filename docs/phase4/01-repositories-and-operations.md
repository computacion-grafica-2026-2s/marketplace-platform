# Phase 4: Repositories, Environments and Operations

Requirement R-01 ([assumptions](../00-assumptions.md)): **all repositories live in one GitHub organization.** None is created under a personal account.

## 1. GitHub organization

`<ORG_NAME>` is a placeholder. The owner chooses the real organization name.

```text
github.com/<ORG_NAME>/
├── marketplace-platform      (this repository)
├── marketplace-frontend
├── marketplace-backend
└── marketplace-cad-worker
```

Repositories are siblings inside the organization. Git submodules are **not** used to simulate nesting.

### Organization setup checklist

1. Create the organization (free plan is enough to start). Require two-factor authentication for members.
2. Create the four repositories **inside the organization** (private by default).
3. Teams and access (least privilege):

| Team | Repositories | Permission |
|---|---|---|
| `maintainers` | all four | Admin |
| `backend` | `marketplace-backend`, `marketplace-platform` | Write |
| `frontend` | `marketplace-frontend`, `marketplace-platform` | Write |
| `cad` | `marketplace-cad-worker` | Write |

4. Branch protection on `main` in every repository: pull request required, at least one approving review, required status checks (the CI jobs in section 6), no force pushes, no direct pushes.
5. Organization-level secrets and per-repository environments (`staging`, `production`) with required reviewers for production deploys. Secrets are never committed.
6. Enable Dependabot alerts and secret scanning (push protection) for the organization.
7. Add `CODEOWNERS`, issue templates and pull-request templates to each repository. Protect tags matching `v*` for releases.
8. Use the organization's GitHub Container Registry (or another registry) for images, scoped to the organization.

## 2. Repository ownership and boundaries

| Repository | Owns | Does not own |
|---|---|---|
| `marketplace-platform` | Architecture docs, ERD and ADRs, local Docker Compose, env examples, integration scripts, deployment and backup docs, conventions | Application code |
| `marketplace-backend` | FastAPI app, SQLAlchemy models, **the database schema and Alembic migrations**, domain logic (planning, pricing, quotation), job coordination, auth, email orchestration, the API contract (OpenAPI), the CAD and job contract schemas as source of truth | Frontend code, Inventor automation |
| `marketplace-frontend` | Next.js app: dashboard, configurators, quotation progress and history, confirmation page, admin screens | Database models, business rules (price, schedule) |
| `marketplace-cad-worker` | Worker app, mock mode, Inventor integration, template allowlist, PDF export, work-directory cleanup | Database schema, business logic |

### Contracts between repositories

| Consumer | Provider | Contract | Mechanism |
|---|---|---|---|
| Frontend | Backend | OpenAPI document (`/openapi.json`) | Generated TypeScript types in CI. A breaking diff fails the build |
| CAD worker | Backend | `cad-job` and `cad-result` JSON Schemas (`contract_version`) plus the internal HTTP endpoints | Schemas taken from a backend release tag. Contract tests run in both repos |
| Backend | CAD worker (mock) | The same schemas | The mock worker passes the same contract tests |
| All | Platform | Compatible-version matrix and Compose setup | Documented in `marketplace-platform/docs` |

No repository holds a competing copy of SQLAlchemy models. The canonical copy of the contract schemas lives in `marketplace-backend`. The copy in this platform repo ([`cad-contract/`](../phase3/cad-contract/)) is the **design baseline** that the backend repo adopts when it is created.

## 3. Repository structures and README outlines

**marketplace-platform**

```text
docs/  compose/  env-examples/  scripts/  .github/workflows/  README.md  .gitignore
```

README: purpose, repo map, how to start the full stack, version compatibility matrix, doc index.

**marketplace-backend**

```text
app/ (see phase3/01-backend-architecture.md)  migrations/  tests/  scripts/
.env.example  pyproject.toml  Dockerfile  README.md  .github/workflows/
```

README: stack, setup, running API and workers, migrations and seed, tests, module rules, contracts owned, release process.

**marketplace-frontend**

```text
src/app/ (routes)  src/components/  src/lib/api/ (generated client)  tests/
.env.example  package.json  Dockerfile  README.md  .github/workflows/
```

README: setup, API type generation, environment, design guidelines (minimal, off-white, neutral, responsive), tests.

**marketplace-cad-worker**

```text
src/ (worker, contract, mock_worker, inventor/)  tests/  samples/
.env.example  Dockerfile (mock)  README.md  .github/workflows/
```

README: supported contract version, mock mode, real Windows setup (later), allowlist configuration, spike checklist.

## 4. Local development

Goal: a new developer runs everything **without Inventor**.

1. Clone the four repositories from the organization as siblings:

   ```text
   workspace/
   ├── marketplace-platform/
   ├── marketplace-backend/
   ├── marketplace-frontend/
   └── marketplace-cad-worker/
   ```

   The platform folder may have any name. Only its position matters, because the Compose build paths (`../../marketplace-backend` and so on, relative to `compose/`) expect the three application repos in the **same parent folder** as the platform folder. For example, on the original author's machine the platform repo is cloned into `comp_grafica/marketplace_proj` and the others into `comp_grafica/marketplace-backend`, `comp_grafica/marketplace-frontend` and `comp_grafica/marketplace-cad-worker`.

2. In `marketplace-platform`: copy `compose/.env.example` to `compose/.env`, and copy each file in `env-examples/` to `compose/env/<name>.env` (`backend`, `frontend`, `cad-worker`). Replace every `replace_me`.
3. Start the stack: `docker compose -f compose/docker-compose.yml up --build`. It runs PostgreSQL, Mailpit, migrations and seed, backend, quotation worker, email worker, mock CAD worker and frontend.
4. Open the frontend at `http://localhost:3000`, the API docs at `http://localhost:8000/docs`, and Mailpit at `http://localhost:8025`.
5. Register, configure a product and request a quotation. The mock worker produces a placeholder PDF, and Mailpit shows the email with the confirm link.
6. Run tests per repository: backend `pytest`, frontend `npm test`, worker `pytest`.

To work on a single repository, start only PostgreSQL and Mailpit (`docker compose -f compose/docker-compose.yml up postgres mailpit`) and run the app from source. Frontend and backend work never needs Inventor.

**Validation status:** the Compose file passes `docker compose config` (checked in a temporary copy with the env files in place). It has not been brought up, because the sibling repositories do not exist yet.

## 5. Environment variables and secrets

Example files: [`backend.env.example`](../../env-examples/backend.env.example), [`frontend.env.example`](../../env-examples/frontend.env.example), [`cad-worker.env.example`](../../env-examples/cad-worker.env.example), [`compose/.env.example`](../../compose/.env.example).

| Variable | Service | Purpose |
|---|---|---|
| `APP_ENV`, `APP_SECRET_KEY`, `APP_BASE_URL`, `CORS_ALLOWED_ORIGINS` | backend | Environment, signing key, frontend URL for links, allowed origin |
| `DATABASE_URL` | backend | PostgreSQL connection |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USERNAME`, `EMAIL_PASSWORD`, `EMAIL_FROM`, `EMAIL_USE_STARTTLS`, `EMAIL_MAX_ATTACHMENT_BYTES`, `EMAIL_TIMEOUT_SECONDS`, `DOWNLOAD_LINK_TTL_MINUTES`, `API_PUBLIC_URL` | backend | SMTP sender and the signed download link (A-09, A-10) |
| `CAD_WORKER_ENABLED`, `CAD_TEMP_DIRECTORY`, `CAD_PDF_RETENTION_HOURS`, `CAD_WORKER_API_KEY`, `CAD_CONTRACT_VERSION`, `CAD_MAX_PDF_BYTES`, `CAD_JOB_LOCK_TIMEOUT_SECONDS`, `INTERNAL_API_ENABLED` | backend | CAD coordination |
| `WORKER_POLL_INTERVAL_SECONDS`, `JOB_LOCK_TIMEOUT_SECONDS` | backend | Background worker polling and stuck-job lock timeout |
| `QUOTATION_VALIDITY_DAYS`, `DEFAULT_CURRENCY`, `WORKING_DAYS`, `CONFIRMATION_SHORTFALL_POLICY`, `CONFIRMATION_REQUIRES_REVIEW`, `CONFIRMATION_RATE_LIMIT_PER_MINUTE` | backend | Business defaults (A-01 to A-08) and the confirmation rate limit |
| `SEED_ADMIN_EMAIL`, `SEED_ADMIN_PASSWORD` | backend (dev only) | Development admin |
| `NEXT_PUBLIC_API_BASE_URL` | frontend | Public API URL (browser-safe) |
| `BACKEND_INTERNAL_URL`, `CAD_WORKER_API_KEY`, `CAD_WORKER_ID`, `CAD_CONTRACT_VERSION`, `POLL_INTERVAL_SECONDS` | cad-worker | Contract endpoint and credentials |
| `WORKER_MODE`, `MOCK_CAD_DELAY_SECONDS`, `MOCK_CAD_FAIL_MODE`, `MOCK_TEMPLATE_ALLOWLIST` | cad-worker | Mock behavior |
| `INVENTOR_TEMPLATE_DIRECTORY`, `INVENTOR_WORK_DIRECTORY` | cad-worker (real, later) | Machine-specific paths, set per host, never hardcoded |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Compose | Local database container |

Secret-handling policy:

- `.env` files are ignored by Git (see `.gitignore`). Only `*.example` files with placeholders are committed.
- Settings are loaded and validated at startup with Pydantic Settings. A missing required value stops the process.
- Development, test and production use separate configuration. The test configuration never points at a real SMTP provider or production database.
- Production secrets come from the deployment environment or a secret manager (GitHub environment secrets for CI and deploy). Rotating a leaked secret is a documented runbook step.
- Only intentionally public values use the `NEXT_PUBLIC_` prefix. Database and email credentials, signing keys and worker keys never appear in frontend variables.
- CAD worker configuration is separate from backend configuration.
- No credentials, hostnames or Inventor paths are hardcoded in code.

## 6. CI outlines (GitHub Actions, one pipeline per repository)

| Repository | Jobs | Required to merge |
|---|---|---|
| backend | Lint and format (ruff), type check (mypy, if adopted), `pytest` against a PostgreSQL service container, **migration check** (`alembic upgrade head` on an empty database, then `alembic check` for drift), OpenAPI export as an artifact, import-boundary check, image build | yes |
| frontend | ESLint, `tsc --noEmit`, unit tests, API type generation from the backend OpenAPI artifact (fail on drift), `next build` | yes |
| cad-worker | Mock-mode and contract tests (Linux). A Windows job for the real worker once it exists. A controlled Inventor integration test on a self-hosted Windows runner, run manually or nightly, not on every pull request | Linux jobs: yes |
| platform | `docker compose config`, markdown link check, Mermaid render check, `schema.sql` applied to an empty PostgreSQL service container, JSON Schema and OpenAPI lint | yes |
| cross-repo | Integration workflow that starts the Compose stack with the mock worker and runs an end-to-end smoke test (register, quote, receive the email in Mailpit, confirm, check the reservation) | on release candidates |

Releases: pull request review, then tagged semantic versions (`vMAJOR.MINOR.PATCH`) per repository, with release notes listing contract versions.

## 7. Versioning policy

- **API:** URL major version (`/api/v1`). Additive changes (new optional fields, new endpoints) stay in `v1`. Removing a field or changing its meaning needs `v2` with an overlap period.
- **Worker contract:** `contract_version` is `MAJOR.MINOR` in every job and result. A worker accepts jobs with a supported MAJOR and ignores unknown optional fields within it. A MINOR change adds optional fields only. A MAJOR change requires backend and worker to support both versions during rollout. The backend sends the highest version the worker declares in `supported_contract_versions`.
- **Database:** only the backend repository changes the schema, through Alembic migrations. Production migrations are forward-only and must stay compatible with the previous app version (expand and contract) to allow rolling deploys.
- **Compatibility matrix:** the platform repository keeps a table of which tags of frontend, backend and worker work together.

## 8. Deployment and backup notes

**Environments:** Linux hosting for frontend, backend, workers and PostgreSQL. A separate Windows host for the real CAD worker (later). Local development uses Compose.

- PostgreSQL is **never exposed to the public internet**. The application connects over a private network. The Windows worker uses only the backend's internal HTTP endpoints (private network or VPN), not the database.
- TLS terminates at a reverse proxy. Internal endpoints (`/internal/*`) are not routed publicly.
- The reverse proxy must limit the request body size for `/api/v1/internal/` (a little above `CAD_MAX_PDF_BYTES`) because the application reads an upload fully before checking its size. Restrict `/api/v1/internal/` to the private network or VPN.
- Run migrations as a separate deploy step before starting new application versions.
- Run at least one process of each worker type: `quotation_worker`, `email_worker`, and a CAD worker (mock in staging, real in production later).
- **Backups:** daily full backup (`pg_dump`, or a physical backup with WAL archiving if point-in-time recovery is needed). Retention of 14 to 30 days (to be confirmed). Store backups encrypted and off the database host. Run a **restore test** on a schedule and before releases that change the schema. Temporary PDFs are not backed up, since they are disposable.
- **Monitoring:** health endpoints, queue depth and age of the oldest `PENDING` job, `DEAD` jobs, email failure rate, CAD failure rate, and the stock reconciliation check (`reserved_quantity` against active reservations).
- **Operational data retention:** `jobs` and `email_logs` hold personal data (recipient address). The business decides how long to keep them.
