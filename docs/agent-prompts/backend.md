# Backend Prompts (`marketplace-backend`)

Open `marketplace-backend` as the workspace. Paths below are relative to the platform repo (`marketplace_proj/`). Attach the listed files to each session. Common rules: [README](README.md). Steering file to install first: [`steering/backend.md`](steering/backend.md).

---

## B1. Foundation

**Mode:** Spec, supervised. **Attach:** `docs/phase3/01-backend-architecture.md`, `docs/phase1/schema.sql`, `docs/phase1/01-erd-core.md`, `docs/phase1/03-quotations-orders-jobs.md`, `docs/phase4/01-repositories-and-operations.md`, `env-examples/backend.env.example`, `docs/adr/0001-postgresql-only-modular-monolith.md`.

```text
You are building the foundation of marketplace-backend, a FastAPI modular monolith on PostgreSQL. The design is complete in the attached documents. Do not redesign it.

First: copy docs/agent-prompts/steering/backend.md from the platform repo into .kiro/steering/ in this repo.

Build:
1. Python project (pyproject.toml, Python 3.12 or newer, ruff, mypy, pytest, pytest-asyncio only if needed). Package layout exactly as in docs/phase3/01-backend-architecture.md ("Package layout"), with empty module packages and one-line docstrings stating each module's responsibility.
2. app/core/config.py: Pydantic Settings that load and validate every variable in env-examples/backend.env.example. Missing required values must stop startup. Provide .env.example (placeholders only) and an .gitignore that ignores .env.
3. app/core/database.py: SQLAlchemy 2 engine and session factory using psycopg 3. One session per request. Services own transactions.
4. SQLAlchemy 2 models for EVERY table in docs/phase1/schema.sql, using UUID primary keys, NUMERIC (Decimal) for money and quantities, TIMESTAMPTZ, JSONB, and the same CHECK constraints, unique constraints and indexes. Keep models inside the owning module (ownership table in docs/phase3/01-backend-architecture.md).
5. Alembic initial migration that produces the same schema as docs/phase1/schema.sql, including the set_updated_at function, the updated_at triggers, quotation_snapshot_guard and quotation_materials_guard triggers. Hand-write trigger and function DDL with op.execute.
6. GET /api/v1/health (process up) and GET /api/v1/health/ready (database reachable).
7. Common error envelope and exception handlers in app/core/exceptions.py: {"error": {"code","message","correlation_id","details"}}. Add a correlation-id middleware and structured JSON logging that never logs request bodies or token path segments.
8. Dockerfile, and a GitHub Actions workflow: ruff, mypy, pytest with a PostgreSQL 16 service container, "alembic upgrade head" on an empty database, "alembic check" for model/migration drift.
9. README: setup, run, test, migration commands.

Acceptance criteria (all must be demonstrated by tests or commands):
- "alembic upgrade head" on an empty PostgreSQL 16 creates the same 21 tables and 9 triggers as docs/phase1/schema.sql. Add a test that compares table names, constraint names and trigger names between the migration result and schema.sql applied to a second empty database.
- "alembic check" reports no drift.
- Behavior tests (port them from these cases, they were verified against schema.sql): duplicate email differing only by case is rejected; materials.reserved_quantity > on_hand_quantity is rejected; quotation_materials where planned + missing != required is rejected; changing configuration or total_price of a quotation in status GENERATING_CAD is rejected while changing only its status is allowed; updating quotation_materials after the quotation is SENT is rejected; a second order for the same quotation is rejected; duplicate job idempotency_key is rejected; a PROCESSING job without locked_at/locked_by is rejected; an invalid status is rejected.
- Starting the app without DATABASE_URL fails with a clear message.
- /health and /health/ready tested.

Out of scope: authentication, any business endpoint, seed data, workers.

If the models and schema.sql disagree, stop and ask. When done, push a branch and open a pull request into main. Report what was built and any open question.
```

---

## B2. Authentication

**Mode:** Spec. **Attach:** `docs/phase3/04-reliability-and-security-policy.md`, `docs/phase3/02-api-summary.md`, `docs/phase3/openapi-draft.yaml` (auth paths), `docs/phase1/01-erd-core.md` (users).

```text
Implement the authentication and users modules of marketplace-backend according to the attached documents.

Scope:
- POST /auth/register, /auth/login, /auth/refresh, /auth/logout, GET /auth/me as in openapi-draft.yaml.
- Argon2id password hashing (argon2-cffi). Minimum password length 12, no composition rules.
- Short-lived access token (15 minutes, JWT signed with APP_SECRET_KEY). Rotating refresh token in an HttpOnly, Secure, SameSite cookie, stored hashed server-side, revocable. Use the refresh_tokens table that already exists in docs/phase1/schema.sql and in the B1 migration (token_hash, family_id, used_at, revoked_at). No schema change is expected in this task.
- Role dependencies: require_user, require_admin. Inactive users cannot log in.
- Rate limiting: login 5/min per IP and per account, register 5/hour per IP. Return 429 with Retry-After. Use an in-process or PostgreSQL-backed limiter (no Redis).
- Login errors never reveal whether an email exists.
- Password recovery is a documented later item: do not implement it, but leave a TODO note in the README.

Acceptance criteria (tests):
- Register, login, me, refresh, logout happy path.
- Duplicate email (case-insensitive) returns 409 EMAIL_ALREADY_REGISTERED.
- Wrong password and unknown email return the same 401 INVALID_CREDENTIALS response.
- Refresh token reuse after rotation is rejected and revokes the token family.
- A customer calling an admin-only dependency gets 403. An unauthenticated call gets 401.
- Password hashes never appear in responses or logs.
- Rate limit returns 429 after the threshold.

Out of scope: product, quotation or order endpoints, email sending.
Open a pull request into main when done.
```

---

## B3. Catalog and configuration

**Mode:** Spec. **Attach:** `docs/phase1/01-erd-core.md` (parameter type system), `docs/phase1/02-bom-operations-dag.md`, `docs/phase3/02-api-summary.md`, `docs/phase3/openapi-draft.yaml` (products paths), `docs/phase3/03-cad-and-email-contracts.md` (parameter mapping).

```text
Implement the products and configuration modules and the seed data.

Scope:
1. GET /products (active SELLABLE products only), GET /products/{id}, GET /products/{id}/parameters, POST /products/{id}/validate-configuration.
2. configuration module with pure domain code (no database) that validates and normalizes a configuration against ProductParameter definitions: required parameters, defaults, NUMBER/INTEGER min/max/step, ENUM options, BOOLEAN, rejection of unknown keys, canonical Decimal values. It returns per-parameter errors with stable codes (REQUIRED, OUT_OF_RANGE, NOT_IN_STEP, NOT_INTEGER, INVALID_OPTION, WRONG_TYPE, UNKNOWN_PARAMETER).
3. A function that maps a normalized configuration to the CAD job "parameters" array (name, inventor_parameter_name, value, unit) as defined by docs/phase3/cad-contract/cad-job.schema.json. Validate its output against that schema in tests.
4. Idempotent seed scripts (upsert by code) in scripts/ creating: the four SELLABLE products INTERIOR_STUDY, EXTERIOR_STUDY, MUSIC_BOX, DRONE_CHASSIS and COMPONENT products TABLE and CHAIR, with illustrative parameters. Every seeded value MUST be marked PLACEHOLDER in descriptions or a comment, because no real product data exists. Use the table/chair example from docs/phase1/02-bom-operations-dag.md for INTERIOR_STUDY (table_width 800 to 2000 mm, step 10, default 1200, Inventor parameter Table_Width). Invent minimal, clearly labeled placeholders for the other products, 2 to 4 parameters each.
5. Seed reference and sample data separately: sample data only runs when APP_ENV is development or test.

Acceptance criteria (tests):
- Every error code above is produced by a test.
- Unknown keys rejected. Missing required parameter rejected. Default applied for optional.
- Decimal handling: "1200", 1200 and 1200.0 normalize to the same value.
- The CAD parameter mapping output validates against cad-job.schema.json.
- GET /products returns exactly the four sellable products and never the COMPONENT products.
- Seeds are idempotent: running twice creates no duplicates.
- No hardcoded parameter rules in code: all come from product_parameters rows.

Out of scope: BOM, operations, materials, quotations, admin endpoints.
Open a pull request into main when done.
```

---

## B4. Planning engine (pure domain code)

**Mode:** Spec. **Attach:** `docs/phase1/02-bom-operations-dag.md`, `docs/phase2/01-requirements-and-pricing.md` (requirements part), `docs/phase2/02-scheduling-engine.md`. Can run in parallel with B2 and B3.

```text
Implement the production module's pure domain logic: formula evaluation, BOM expansion, material aggregation, DAG validation, CPM scheduling and the working-day calendar. This is domain code with NO database or HTTP access. Define small dataclasses or Pydantic models as inputs and outputs, plus a thin repository adapter in a separate file that loads them from the tables (the adapter can be tested later in B5).

Implement exactly what the documents specify:
1. Restricted formula language: the grammar in docs/phase1/02-bom-operations-dag.md. Custom tokenizer and recursive-descent parser. NEVER use eval, exec, ast.literal_eval on user text, or any general interpreter. Decimal arithmetic only. Errors: unknown identifier, division by zero, negative result, non-finite value, syntax error. Boolean conditions for operation conditions.
2. DAG validator with rules V1 to V8 and the error codes in that document. Component graph cycle detection (V7).
3. expand_product: operation conditions (skip and reconnect edges), component multiplicity applied once to material demand and never to duration, component input edges.
4. Material aggregation, planned and missing quantities per docs/phase2/01-requirements-and-pricing.md, using available = on_hand - reserved. Aggregation happens at quotation level.
5. Generated procurement nodes, one per material with missing > 0, preceding every consuming operation.
6. CPM scheduler: Kahn topological order with deterministic tie-breaking by node key, ES/EF, unknown-duration propagation, optional fallbacks, critical path with all ties recorded and one deterministic chosen path, stage breakdown by critical-path attribution, known_lower_bound_days labeled as a lower bound only.
7. Working-day calendar: Monday to Friday default, configurable weekdays and holiday list, Day 0 rule, rounding up fractional totals for the date, delivery date function.
8. Estimate status: AVAILABLE or UNAVAILABLE. Unknown durations are never treated as zero.

Acceptance criteria (tests, all required):
- Every worked example in docs/phase2/01-requirements-and-pricing.md: E1 to E6 requirements tables with exact numbers.
- All 15 scheduling scenarios in docs/phase2/02-scheduling-engine.md with exact ES/EF values and totals (10, 13, 10, parallel, overlap, 14, property tests, cycle error, unavailable, 12, 9, unavailable transport, weekend start).
- The delivery date example: calculated Wednesday 2026-11-25, N = 10 gives Tuesday 2026-12-08.
- Validator cases G1 to G12 from docs/phase1/02-bom-operations-dag.md.
- Property-based tests (hypothesis) on random DAGs: ES >= EF of every predecessor, EF = ES + D, total = max EF of terminals, the critical path sums to the total.
- Formula parser rejects injection attempts such as "__import__('os')" and "p.a.__class__".
- Money and quantities use Decimal. No float anywhere in the module (add a test that scans the module source).
- The module imports nothing from fastapi, sqlalchemy or other modules (add an import-linter or test).

Out of scope: pricing, quotation persistence, HTTP endpoints.
Open a pull request into main when done.
```

---

## B5. Quotation workflow and job queue

**Mode:** Spec, supervised. **Attach:** `docs/phase3/01-backend-architecture.md`, `docs/phase3/04-reliability-and-security-policy.md`, `docs/phase2/01-requirements-and-pricing.md` (pricing), `docs/phase1/03-quotations-orders-jobs.md`, `docs/phase1/04-state-machines.md`, `docs/phase3/02-api-summary.md`.

```text
Implement the quotations module, the pricing module part, and the PostgreSQL job queue with the quotation worker. Depends on B3 and B4.

Scope:
1. infrastructure/job_queue: enqueue (with idempotency_key, unique), claim using FOR UPDATE SKIP LOCKED filtered by worker_type and supported job types, success and failure recording in a NEW transaction after the work, retry with exponential backoff and jitter, max_attempts, DEAD handling, stuck-job recovery by lock timeout, per-job-type retry settings from docs/phase3/04-reliability-and-security-policy.md. Execution happens outside the claim transaction.
2. POST /quotations (202): validate configuration with the configuration module, validate destination, insert the quotation (PENDING) and the CALCULATE_QUOTATION job (key calc:{quotation_id}:{run}) in ONE transaction. Capture validity_days, currency and expires_at from settings. Optional Idempotency-Key header. Reject any price, quantity or status fields.
3. GET /quotations (own, paginated), GET /quotations/{id}, GET /quotations/{id}/status. Ownership enforced in the repository query. Foreign ids return 404.
4. app/workers/quotation_worker.py: claim CALCULATE_QUOTATION, run the planning engine (B4) and pricing, write quotation_materials, pricing_snapshot, production_schedule_snapshot, assumptions_snapshot, stage durations, estimate status, delivery date, total price, then set GENERATING_CAD and enqueue GENERATE_CAD_PDF with the CAD job payload (cad-job.schema.json) in the SAME transaction. Follow the state machine exactly.
5. Pricing per docs/phase2/01-requirements-and-pricing.md: lines from pricing_parameters, material_prices, transport_rates. Round once half-up at the end. Missing material price fails with MATERIAL_PRICE_MISSING. Zero-valued or missing pricing parameters set pricing_configured=false in the snapshot. Do NOT invent rates.
6. Failure paths: data errors set FAILED with a safe failure_reason and no retry. Unknown estimate with no fallback sets REQUIRES_REVIEW. Transient errors retry.
7. Periodic EXPIRE_QUOTATIONS job (every 5 minutes) and CLEANUP handling hook (implemented in B7).
8. Seed placeholder materials, prices, BOM operations and transport rates so the table/chair example works end to end (placeholder values from the docs, labeled PLACEHOLDER).

Acceptance criteria (tests):
- Creating a quotation without its job is impossible (rollback test that injects a failure after the quotation insert).
- Two workers claim different jobs concurrently and never the same job (concurrency test).
- A crashed worker's job returns to PENDING after the lock timeout and re-running the handler is idempotent.
- The worked pricing example gives 248.60 and the 12.5 percent margin variant gives 279.68.
- The table/chair scenario produces total duration 10 working days with the stage breakdown 0/5/1/1/3.
- Snapshots are written once. A later change to a material price does not change the stored quotation (test).
- A customer cannot read another customer's quotation (404).
- Status transitions match the state machine. Illegal transitions raise.
- Quotation creation never touches materials.reserved_quantity or on_hand_quantity (test).

Already built and merged, reuse it (read the backend README sections "Planning engine" and "Catalog and configuration" first):
- app/modules/production/domain/ has the pure engine. plan_quotation runs the whole pipeline. app/modules/production/repository.py loads its inputs read-only, but it does NOT read transport_rates, prices or pricing parameters, so this task supplies them (transport duration and price from transport_rates, material prices from material_prices, parameters from pricing_parameters).
- app/modules/configuration/domain.py validates configurations and map_to_cad_parts builds the product and parameters parts of the cad-job payload. Numbers in stored configurations are canonical decimal strings (use configuration_to_json / configuration_from_json).
- Auth dependencies require_user and require_admin exist. Error envelope and codes exist. Import-linter contracts are enforced (run lint-imports): quotations may depend on production, configuration, materials and products, but not the other way round.
- Seed: scripts/seed.py seeds only products, parameters and components. Extend it (idempotent, development/test sample data, all PLACEHOLDER) for materials, prices, operations, dependencies and transport rates per item 8.

Out of scope: CAD HTTP endpoints, email, confirmation.
Open a pull request into main when done.
```

---

## B6. CAD coordination endpoints

**Mode:** Spec. **Attach:** `docs/phase3/03-cad-and-email-contracts.md`, `docs/phase3/cad-contract/*.json`, `docs/phase3/openapi-draft.yaml` (internal-cad paths), `docs/phase3/04-reliability-and-security-policy.md`.

```text
Implement the cad module: the internal HTTP API used by CAD workers, and temporary PDF handling.

Scope:
1. POST /internal/cad/jobs/claim: authenticated by the worker bearer credential (CAD_WORKER_API_KEY, compared in constant time). Claims the next GENERATE_CAD_PDF job (worker_type CAD) with SKIP LOCKED, sets GENERATING_PDF on the quotation, returns the cad-job payload (validated against cad-job.schema.json) or 204. Negotiates contract_version from supported_contract_versions.
2. POST /internal/cad/jobs/{job_id}/result (multipart: result JSON + pdf part): validate the result against cad-result.schema.json, verify PDF size limit and sha256, store the PDF under a random name matching ^[a-f0-9]{32}\.pdf$ in CAD_TEMP_DIRECTORY (never a path from the request), record it in the job result, set job SUCCEEDED, quotation SENDING_EMAIL, and enqueue SEND_QUOTATION_EMAIL (payload validated against send-quotation-email-job.schema.json) in one transaction. Failure results apply the retry policy by error.retryable, ending in quotation FAILED.
3. Idempotency: the same result for the same job returns 200 with no duplicate work. A conflicting result returns 409 CAD_RESULT_CONFLICT.
4. Route /internal/* separately so it can be restricted by network. Add a setting to disable it.
5. Temp PDF retention and orphan cleanup function (age-based) plus the CLEANUP_TEMP_PDF handler.
6. Heartbeat extension of the job lock for long CAD jobs (small endpoint or part of claim).

Acceptance criteria (tests):
- Missing or wrong credential returns 401. Browser JWTs are rejected on /internal.
- Payloads validate against the schemas. An invalid result is rejected with 422.
- PDF written with a random name inside CAD_TEMP_DIRECTORY only. Path traversal attempts in any field have no effect.
- Duplicate result idempotent. Conflicting result 409.
- A retryable failure re-queues the job with backoff, a non-retryable one fails the quotation with a safe message.
- A job abandoned by a dead worker returns to PENDING after the lock timeout.
- Cleanup removes files older than the retention timeout and leaves newer ones.

Out of scope: the worker itself (prompt C1), email.
Open a pull request into main when done.
```

---

## B7. Email

**Mode:** Spec. **Attach:** `docs/phase3/03-cad-and-email-contracts.md` (section 4), `docs/adr/0002-email-sender-interface.md`, `docs/phase2/03-confirmation-and-reservation.md` (token part), `docs/phase1/03-quotations-orders-jobs.md`.

```text
Implement the notifications module: EmailSender, the email worker, token issuance and the quotation email.

Scope:
1. infrastructure/email: EmailSender protocol, EmailMessage and SendResult as in the doc. SmtpEmailSender (STARTTLS optional, settings from EMAIL_*), FakeEmailSender (in-memory, configurable failures) for tests. Classify failures as retryable (timeouts, connection errors, SMTP 4xx) or permanent (SMTP 5xx, invalid recipient).
2. app/workers/email_worker.py handling SEND_QUOTATION_EMAIL and SEND_ORDER_CONFIRMATION_EMAIL, with the idempotent handler steps in the doc: stop if the quotation is already SENT; in a short transaction revoke any live confirmation token and create a new one (256-bit random, URL-safe, only the SHA-256 hash stored); render from the quotation SNAPSHOT, not live master data; choose attachment or download link by EMAIL_MAX_ATTACHMENT_BYTES; call the sender OUTSIDE any transaction; write email_logs rows (PENDING then ACCEPTED or FAILED); on acceptance set the quotation SENT, sent_at, enqueue CLEANUP_TEMP_PDF and delete the PDF.
3. Retry and failure behavior from docs/phase3/04-reliability-and-security-policy.md. On exhausted retries the quotation becomes FAILED and the PDF is kept until the retention timeout.
4. Email templates (plain text and HTML): product and configuration summary, price and the breakdown lines, stage breakdown, estimated delivery date or "estimate unavailable" with a disclaimer that transport time is an approximation, expiration date and time zone, Confirm order button linking to APP_BASE_URL/confirm/{token}, PDF attachment. Keep templates in files, not inline strings. Escape all user-provided values.
5. Short-lived signed download link fallback for oversized PDFs (time-limited, one quotation scope).
6. Never log the raw token, the confirm link or SMTP credentials.

Acceptance criteria (tests):
- With FakeEmailSender: the happy path produces one email with the PDF attached, a link containing a token whose hash matches the confirmation_tokens row, and email_logs ACCEPTED.
- A retryable failure keeps the PDF and retries without creating duplicate emails or duplicate live tokens (exactly one live token at any time).
- A permanent failure ends in FAILED with a safe reason.
- Running the handler twice sends one email.
- Oversized PDF uses the download-link mode.
- HTML escaping test with a hostile product or destination value.
- The raw token is absent from logs (caplog test).
- Manual check documented in the README: run against Mailpit from docker compose and view the email.

Out of scope: the confirmation endpoints (B8).
Open a pull request into main when done.
```

---

## B8. Orders and confirmation

**Mode:** Spec, supervised. **Attach:** `docs/phase2/03-confirmation-and-reservation.md`, `docs/phase1/04-state-machines.md`, `docs/phase1/schema.sql`, `docs/phase3/02-api-summary.md`.

```text
Implement the orders and inventory modules: the confirmation endpoints and the atomic reservation. This is the most concurrency-sensitive part of the system. Follow docs/phase2/03-confirmation-and-reservation.md step by step.

Scope:
1. GET /confirmations/{token}: read-only preview (quotation summary, can_confirm, reason). It never changes state. Rate limited.
2. POST /confirmations/{token}: requires the owner's session (D-09) and the token. One transaction exactly as specified: lock the token row, lock the quotation, return the existing order if one exists, reject revoked/expired/invalid-status, lock materials ORDER BY id with FOR UPDATE, check available = on_hand - reserved against the quotation_materials snapshot, reject the whole confirmation on any shortfall (INSUFFICIENT_STOCK, no order row, last_outcome recorded), otherwise insert the order and the reservations, increase reserved_quantity, mark the quotation ACCEPTED, mark the token used and enqueue SEND_ORDER_CONFIRMATION_EMAIL.
3. GET /orders and GET /orders/{id} (own, paginated, 404 for foreign ids).
4. inventory module owns reservation writes and is called by orders in the same session.
5. EXPIRE_QUOTATIONS job implementation marks expired quotations and revokes tokens. Confirmation checks expiry independently of this job.
6. Admin order status transitions (IN_PRODUCTION, COMPLETED, CANCELLED) with the stock effects in docs/phase1/04-state-machines.md (release on cancel, consume on complete).
7. A reconciliation function: per material, reserved_quantity equals the sum of ACTIVE reservation quantities. Expose it for the admin report in B9.

Acceptance criteria (tests, all cases C1 to C13 in the spec):
- Happy path updates stock by exact amounts and creates reservation rows.
- Sequential double POST returns the same order and changes stock once.
- Real concurrency test (two database connections, threads or processes): two simultaneous confirmations of ONE quotation create exactly one order. Two quotations competing for the last stock: exactly one wins, no negative stock, no partial reservation.
- A shortfall on one of several materials reserves nothing.
- Expired quotation returns QUOTATION_EXPIRED, no stock change.
- Failure injected after the reservation inserts rolls back everything.
- GET preview called repeatedly changes nothing.
- Wrong user gets 404 with no information leak.
- Reconciliation holds after every scenario.
- Cancel releases reservations and decrements reserved_quantity. Complete consumes them.

Out of scope: frontend, review-based policies (alternate A-06/A-08 policies stay unimplemented).
Open a pull request into main when done.
```

---

## B9. Admin API

**Mode:** Spec. **Attach:** `docs/phase3/02-api-summary.md`, `docs/phase3/openapi-draft.yaml` (admin paths), `docs/phase1/01-erd-core.md`, `docs/phase2/01-requirements-and-pricing.md`.

```text
Implement the admin endpoints listed in the API summary and OpenAPI draft: products and parameters, materials, append-only prices, inventory adjustments, transport rates, pricing parameters, quotation review (list, recalculate), order status (from B8), job monitoring and the stock reconciliation report.

Rules:
- All routes require the ADMIN role (403 for customers, 401 unauthenticated).
- Every write inserts an admin_audit_log row with before and after values in the SAME transaction as the change.
- Prices and pricing parameters are append-only (new effective-dated rows, never UPDATE).
- Inventory adjustment cannot set on_hand below reserved_quantity (409). Use row locks.
- Saving operations, dependencies or formulas runs the validators from B4 (DAG V1 to V8, formula parse and test evaluation) and rejects invalid data with details.
- Recalculate only works for REQUIRES_REVIEW quotations, creates a new job with an incremented run number in the idempotency key.
- Do not expose password hashes, tokens or raw job payloads containing personal data. Job listing shows status, attempts, last_error, timestamps and ids only.

Acceptance criteria (tests): role checks on every route, audit rows for every write, append-only price behavior and current-price lookup, invalid DAG and formula rejection, inventory floor check, recalculation of a REQUIRES_REVIEW quotation reaching a delivered estimate after the missing lead time is supplied.

Out of scope: admin UI (prompt F5).
Open a pull request into main when done.
```
