# Phase 3a: Backend Module Architecture and Quotation Workflow

Repo: `marketplace-backend`. Decision: [ADR-001](../adr/0001-postgresql-only-modular-monolith.md).

## Technology

Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic and Pydantic Settings, psycopg, pytest, httpx. Graph and scheduling logic is plain Python domain code (NetworkX only if it clearly helps). FastAPI's OpenAPI output is the contract for the frontend ([draft](openapi-draft.yaml)). Request and response schemas are separate from persistence models.

## Package layout

```text
backend/
├── app/
│   ├── main.py
│   ├── core/            config.py security.py database.py exceptions.py
│   ├── modules/
│   │   ├── authentication/   users/   products/   configuration/   materials/
│   │   ├── production/       quotations/   orders/   inventory/   cad/   notifications/
│   ├── infrastructure/
│   │   ├── persistence/   job_queue/   email/   inventor/
│   └── workers/         quotation_worker.py  cad_worker.py  email_worker.py
├── migrations/  tests/  scripts/  .env.example  pyproject.toml  README.md
```

Each module has `api.py` (routers), `schemas.py` (Pydantic), `service.py` (use cases), `repository.py` (SQLAlchemy access), `models.py` (persistence) and `domain/` (pure logic).

## Module diagram and ownership

```mermaid
flowchart TB
    API[FastAPI routers] --> Auth[authentication / users]
    API --> Prod[products]
    API --> Conf[configuration]
    API --> Quot[quotations]
    API --> Ord[orders]
    API --> Mat[materials]
    Conf --> Prod
    Quot --> Conf
    Quot --> Mat
    Quot --> Plan[production]
    Quot --> Jobs[job_queue]
    Plan --> Mat
    Plan --> Prod
    Ord --> Inv[inventory]
    Ord --> Quot
    Ord --> Jobs
    Inv --> Mat
    CAD[cad coordination] --> Jobs
    CAD --> Quot
    Notif[notifications] --> Jobs
    Notif --> Email[infrastructure/email EmailSender]
    CAD --> Inventor[infrastructure/inventor contract]
```

| Module | Owns tables | Responsibility |
|---|---|---|
| authentication, users | `users` | Registration, login, tokens, roles, password recovery |
| products | `products`, `product_parameters` | Catalog, parameter definitions, template ids |
| configuration | none | Validate and normalize configurations, map names to Inventor names |
| materials | `materials`, `material_prices`, `pricing_parameters`, `transport_rates`, `admin_audit_log` | Admin-maintained master data |
| production | `product_components`, `production_operations`, `operation_*` | BOM expansion, aggregation, DAG validation, CPM schedule (pure domain code) |
| quotations | `quotations`, `quotation_materials` | Pricing, snapshots, expiry, quotation lifecycle |
| orders | `orders`, `confirmation_tokens` | Confirmation, order lifecycle |
| inventory | `inventory_reservations` | Reservation writes and stock counters (called by orders, same transaction) |
| cad | none | Enqueue and track CAD jobs, receive temporary PDF |
| notifications | `email_logs` | Templates, send attempts, retries |
| infrastructure/job_queue | `jobs` | Enqueue, claim, retry, recovery |

### Dependency rules

1. A module changes only the tables it owns. Cross-module use goes through the other module's `service` interface, never its tables or repositories.
2. `production` and `configuration` domain code is pure (no database, no HTTP) so it is unit-testable.
3. `orders` calls `inventory` inside the **same** database session so confirmation is one transaction.
4. Dependency direction is as drawn. No cycles between modules. A lint rule (import-linter or equivalent) enforces it.
5. Routers contain no business logic. Services own transactions.
6. `infrastructure/*` implements interfaces defined by modules (`EmailSender`, `CadExecutor`, `JobQueue`). Modules depend on the interface, not the implementation.

## Quotation workflow (end to end)

```mermaid
sequenceDiagram
    actor C as Customer
    participant API as FastAPI
    participant DB as PostgreSQL
    participant BW as Backend worker
    participant CW as CAD worker (mock or Windows)
    participant EW as Email worker
    participant SMTP as SMTP provider

    C->>API: POST /quotations (configuration, destination)
    API->>DB: tx: insert quotation PENDING + job CALCULATE_QUOTATION
    API-->>C: 202 quotation id
    loop polling
        C->>API: GET /quotations/{id}/status
    end
    BW->>DB: claim CALCULATE_QUOTATION (SKIP LOCKED)
    BW->>BW: requirements, price, schedule
    BW->>DB: tx: snapshots + status GENERATING_CAD + job GENERATE_CAD_PDF
    CW->>DB: claim GENERATE_CAD_PDF (worker_type=CAD)
    CW->>CW: update model, export PDF
    CW->>API: POST /internal/cad/jobs/{id}/result (PDF upload)
    API->>DB: tx: temp PDF ref in job result, SENDING_EMAIL, job SEND_QUOTATION_EMAIL
    EW->>DB: claim SEND_QUOTATION_EMAIL
    EW->>DB: tx: revoke old token, store new token hash
    EW->>SMTP: send email with PDF and confirm link (raw token)
    EW->>DB: tx: email_logs ACCEPTED, status SENT, job CLEANUP_TEMP_PDF
    EW->>EW: delete temp PDF (or by cleanup job)
```

### Step ownership

| Step | Module | Job type | Worker |
|---|---|---|---|
| Validate configuration | configuration | none (synchronous in request) | API |
| Create quotation and job | quotations + job_queue | enqueues `CALCULATE_QUOTATION` | API |
| Requirements, price, schedule | quotations, production, materials | `CALCULATE_QUOTATION` | `quotation_worker` |
| CAD generation | cad | `GENERATE_CAD_PDF` | CAD worker |
| Receive PDF | cad | (API call from CAD worker) | API |
| Issue token and send email | orders (token), notifications | `SEND_QUOTATION_EMAIL` | `email_worker` |
| Delete temp PDF | cad | `CLEANUP_TEMP_PDF` | `quotation_worker` |
| Mark expired | quotations | `EXPIRE_QUOTATIONS` (periodic) | `quotation_worker` |
| Confirm order | orders, inventory | none (synchronous) | API |
| Order confirmation email | notifications | `SEND_ORDER_CONFIRMATION_EMAIL` | `email_worker` |

Price calculation and scheduling may run independently after requirement resolution. In the first version they run in one job. CAD generation starts only after the data needed for the email is complete (the next job is enqueued in the calculation transaction).

## Job queue design

- **Enqueue (outbox):** the business row and its job are inserted in one transaction, using `idempotency_key` (for example `calc:{quotation_id}`), so a quotation cannot exist without its job, and double enqueue is harmless.
- **Claim:**

```sql
WITH next AS (
  SELECT id FROM jobs
  WHERE status = 'PENDING' AND worker_type = :worker_type
    AND job_type = ANY(:supported_types) AND available_at <= now()
  ORDER BY available_at
  FOR UPDATE SKIP LOCKED
  LIMIT 1)
UPDATE jobs SET status='PROCESSING', attempts=attempts+1,
       locked_at=now(), locked_by=:worker_id
FROM next WHERE jobs.id = next.id RETURNING jobs.*;
```

  Commit. Execute outside the transaction. Record the outcome in a new transaction.
- **Retry and backoff:** see the [policy](04-reliability-and-security-policy.md). Next `available_at = now() + base * 2^(attempt-1)` with jitter, capped.
- **Stuck jobs:** a periodic recovery query returns `PROCESSING` jobs with `locked_at < now() - lock_timeout` to `PENDING` (or `DEAD` when attempts are exhausted). Handlers are idempotent, so a second run is safe.
- **Routing:** workers claim only their `worker_type` and the job types they implement. The Windows worker claims only `CAD` jobs.
- **Worker database access:** the real CAD worker should not hold broad database credentials. Preferred: it uses a restricted database role limited to claiming `CAD` jobs, or it polls a backend internal API instead. This is decided in the [CAD contract doc](03-cad-and-email-contracts.md).
- **Logging:** structured logs with job id and quotation id, no secrets or personal data.

## Error handling

A common error envelope (see [API summary](02-api-summary.md)). Domain exceptions map to HTTP status codes in one place (`core/exceptions.py`). Unexpected errors return a generic 500 with a correlation id and are logged in detail server-side only.

## Checklist: every workflow step has an owner and job type

All rows of the step-ownership table above name a module and, where asynchronous, a job type. The same job types appear in `jobs.job_type` CHECK in [`schema.sql`](../phase1/schema.sql).
