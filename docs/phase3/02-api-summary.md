# Phase 3b: API Summary

Machine-readable draft: [`openapi-draft.yaml`](openapi-draft.yaml) (parses, all `$ref`s resolve, 29 paths). Not yet checked with a dedicated OpenAPI linter. The FastAPI-generated document replaces it once the backend exists, and the frontend generates TypeScript types from that.

Base path: `/api/v1`. JSON only (except the internal PDF upload).

## Conventions

- **Errors:** `{ "error": { "code", "message", "correlation_id", "details": [] } }`. `code` is stable and machine-readable, `message` is safe for display. No stack traces or SQL.
- **Status codes:** 200, 201, 202 (async accepted), 204, 401 (not authenticated), 403 (wrong role), 404 (not found **or not owned**, indistinguishable), 409 (state conflict), 410 (expired or revoked), 422 (validation), 429 (rate limit with `Retry-After`).
- **Pagination:** `page` (default 1) and `page_size` (default 20, max 100). Responses carry `items`, `page`, `page_size`, `total`.
- **Money and quantities:** decimal **strings**, never floats.
- **Timestamps:** ISO 8601 UTC. Delivery estimate is a `date`.
- **Polling:** clients poll `GET /quotations/{id}/status` every 3 seconds, backing off to 10 seconds. No WebSockets or SSE initially.
- **Versioning:** URL prefix `/api/v1`. Breaking changes need `/api/v2`. Additive changes are allowed.

## Endpoint map (module and role)

| Method and path | Module | Role | Notes |
|---|---|---|---|
| POST `/auth/register` | authentication | public | Rate limited |
| POST `/auth/login` | authentication | public | Rate limited. Short-lived access token. Refresh token in an HttpOnly, Secure cookie |
| POST `/auth/refresh`, `/auth/logout` | authentication | public / user | Refresh token rotation |
| GET `/auth/me` | users | user | |
| GET `/products`, `/products/{id}` | products | user | Active `SELLABLE` products only |
| GET `/products/{id}/parameters` | products | user | Drives the configurator |
| POST `/products/{id}/validate-configuration` | configuration | user | No persistence |
| POST `/quotations` | quotations | customer | 202, async. Creates quotation and job in one transaction |
| GET `/quotations`, `/quotations/{id}` | quotations | customer (own) | Ownership filter in the query |
| GET `/quotations/{id}/status` | quotations | customer (own) | Polling |
| GET `/confirmations/{token}` | orders | token | Preview, no state change, rate limited |
| POST `/confirmations/{token}` | orders, inventory | customer (owner) | Idempotent confirm. See [spec](../phase2/03-confirmation-and-reservation.md) |
| GET `/orders`, `/orders/{id}` | orders | customer (own) | |
| `/admin/products...` | products, production | admin | Create, update, parameters, and production structure (`operations`, `dependencies`, `materials`, `components`, `component-inputs`) |
| `/admin/materials...`, `/admin/prices`, `/admin/inventory/{id}`, `/admin/transport-rates`, `/admin/pricing-parameters` | materials, inventory | admin | Append-only prices/parameters; every write audited in `admin_audit_log` |
| GET `/admin/quotations`, GET `/admin/quotations/{id}`, POST `.../recalculate` | quotations | admin | Review queue and `REQUIRES_REVIEW` recalculation |
| GET `/admin/orders`, GET `/admin/orders/{id}`, PATCH `/admin/orders/{id}/status` | orders | admin | Overview and `IN_PRODUCTION`, `COMPLETED`, `CANCELLED` |
| GET `/admin/jobs`, POST `/admin/jobs/{id}/retry` | job_queue | admin | Monitoring (safe metadata only) and retry of `DEAD`/`FAILED` jobs |
| GET `/admin/audit-log`, GET `/admin/reports/stock-reconciliation` | admin, inventory | admin | Audit log reader and reserved-vs-active stock reconciliation |
| POST `/internal/cad/jobs/claim`, `/internal/cad/jobs/{id}/result` | cad | CAD worker credential | Not routed publicly (see below) |

## Authorization matrix

| Resource | Anonymous | Customer | Admin |
|---|---|---|---|
| Register, login | yes | yes | yes |
| Product catalog and parameters | no | read | read and write |
| Own quotations and orders | no | read and create | read all |
| Other customers' quotations and orders | no | **no (404)** | read |
| Confirmation preview | token only | token only | token only |
| Confirmation POST | no | token and own session | not applicable |
| Materials, prices, stock, rates, pricing | no | no | read and write |
| Job monitoring | no | no | read |
| Internal CAD endpoints | no | no | no (worker credential only) |

Ownership is enforced in the repository query (`WHERE user_id = :current_user`), not only in the router, and every ownership test returns 404 for foreign ids.

## Security notes

- **No client prices or quantities.** `POST /quotations` has no price, quantity, status or schedule field. Extra fields are rejected.
- **Token handling:** confirmation tokens are 256-bit random and stored as SHA-256 hashes. They never appear in logs (the path is redacted by the logging middleware), and the page sends `Referrer-Policy: no-referrer`.
- **Rate limits** (starting values, tunable): login 5 per minute per IP and per account. Register 5 per hour per IP. Confirmation GET and POST 20 per minute per IP and 10 failed token lookups per hour per IP. Quotation creation 10 per hour per user (abuse and CAD load protection).
- **Destination data** is validated server-side (country code, lengths). It is personal data. It is kept in the quotation snapshot and out of job logs.
- **Internal endpoints** are served on a separate listener or path restricted by network (VPN or private network) and require a per-worker bearer credential.
- **CORS:** only the configured frontend origin. **HTTPS** everywhere in production.

## Stable error codes (initial list)

`VALIDATION_FAILED`, `INVALID_CREDENTIALS`, `UNAUTHENTICATED` (missing or invalid bearer token), `INVALID_REFRESH_TOKEN`, `EMAIL_ALREADY_REGISTERED`, `NOT_FOUND`, `FORBIDDEN`, `RATE_LIMITED`, `QUOTATION_EXPIRED`, `TOKEN_REVOKED`, `INVALID_STATUS`, `INSUFFICIENT_STOCK`, `MATERIAL_PRICE_MISSING`, `ESTIMATE_UNAVAILABLE`, `CAD_RESULT_CONFLICT`, `INTERNAL_ERROR`.

Per-parameter codes returned inside `errors[]` of `validate-configuration`: `REQUIRED`, `OUT_OF_RANGE`, `NOT_IN_STEP`, `NOT_INTEGER`, `INVALID_OPTION`, `WRONG_TYPE`, `UNKNOWN_PARAMETER`.

## Decisions made during implementation

Recorded here so documents and code agree.

- **Numbers in parameter and configuration responses are canonical decimal strings** (`"1200"`, `"12.5"`), not JSON numbers. Booleans stay booleans. This keeps them out of floating point. Frontend code must not convert them to `Number` for arithmetic. (Backend task B3.)
- **The CAD job `parameters[].value` uses JSON numbers** for NUMBER and INTEGER, because the cad-job contract schema requires a number, string or boolean there.
- **Refresh token:** 14 days, rotated on every use, reuse revokes the family. The cookie is HttpOnly, `SameSite=Lax`, path `/api/v1/auth`, and `Secure` outside development and test. (B2.)
- **Rate limiter:** in-process sliding window, valid for a single backend process only. Moving to several processes needs a shared limiter (B2).
- **Production settings:** `APP_SECRET_KEY` and `CAD_WORKER_API_KEY` must not be `replace_me` and must be at least 32 characters when `APP_ENV=production`. `CONFIRMATION_SHORTFALL_POLICY` accepts only `REJECT`.
- **Pricing order (proposal, pending business confirmation A-03):** overhead and margin are each a percentage of the subtotal of all cost lines and are added (not compounded). Tax applies to that result. The total is rounded once, half up to 2 decimals. Quantities are rounded to 4 decimals before pricing. Missing pricing parameters count as 0 and set `pricing_configured=false` in the snapshot. (B5.)
- **Idempotency-Key header on `POST /quotations`:** the schema has no table for it, so the key is stored in the first calculation job payload as `client_idempotency_key`. A repeat within 24 hours with the same user, product, configuration and destination returns the same quotation. The same key with a different body creates a new quotation. (B5.)
- **`failure_reason` holds a stable code, not prose:** `MATERIAL_PRICE_MISSING`, `INVALID_FORMULA`, `INVALID_PRODUCT_STRUCTURE`, `PLANNING_DATA_INVALID`, `CURRENCY_MISMATCH`, `DURATION_UNKNOWN`, `CAD_MAPPING_INVALID`, `ESTIMATE_UNAVAILABLE` (with status `REQUIRES_REVIEW`), `CALCULATION_FAILED` (retries exhausted). Customer-facing text is produced from these codes by the client. (B5.)
- **Quotation state machine detail:** there is no `PENDING` to `FAILED` edge. A quotation whose job fails before it started passes through `CALCULATING` first. `EXPIRE_QUOTATIONS` has a single attempt per run because it is periodic. (B5.)
- **Transport lookup:** exact region row first, then the country default row. A region row with an unknown duration does not fall back to the default. A transport price of NULL counts as 0 and flags `pricing_configured=false`. (B5.)
- **Completed in later tasks (originally deferred in B5):** `CLEANUP_TEMP_PDF` (B6/B7), `QUOTATION_RATE_LIMIT_PER_HOUR` (`10`/hour/user default, `0` disables, B9), and admin quotation recalculation (B9).
- **CAD internal API (B6):** `POST /internal/cad/jobs/claim`, `POST /internal/cad/jobs/{id}/heartbeat` and `POST /internal/cad/jobs/{id}/result`, authenticated only with the worker bearer credential (`CAD_WORKER_API_KEY`). Browser JWTs get 401. The routes are not mounted when `INTERNAL_API_ENABLED` or `CAD_WORKER_ENABLED` is false. `INTERNAL_API_ENABLED` defaults to true in every environment, so production must also restrict `/api/v1/internal/` by network.
  - The claim moves the quotation `GENERATING_CAD` to `GENERATING_PDF` in the same transaction. A job whose contract MAJOR the worker does not support stays `PENDING` (204 to that worker).
  - Result checks: size cap `CAD_MAX_PDF_BYTES` (413), declared size and sha256 match, bytes start with `%PDF-` (422). Files are stored as `<32 hex>.pdf` with mode 0600. A repeated identical result returns 200 `DUPLICATE`, a different one 409 `CAD_RESULT_CONFLICT`.
  - Error codes added: `INVALID_WORKER_CREDENTIAL`, `CAD_LOCK_NOT_HELD`, `CAD_JOB_NOT_CLAIMED`, `CAD_RESULT_CONFLICT`, `CAD_QUOTATION_STATE_INVALID`, `CAD_PDF_INVALID`, `CAD_PDF_TOO_LARGE`. Quotation `failure_reason` values added: `CAD_PAYLOAD_INVALID`, `CAD_GENERATION_FAILED`, `CAD_<category>` for each error category in the result schema. The result `error.message` is never copied to the quotation, only to the job's `last_error`.
  - CAD job lock timeout: `CAD_JOB_LOCK_TIMEOUT_SECONDS` (default 1800), with heartbeat to extend it.
  - Periodic jobs in the quotation worker: `EXPIRE_QUOTATIONS` every 5 minutes and an orphan PDF sweep (`CLEANUP_TEMP_PDF` with `{sweep: true}`) every hour.
- **Known follow-ups from B6 (not fixed yet):** (1) a stale failure result from an earlier attempt can be applied to a later attempt, because the result carries no attempt number. Plan: reject (409 `CAD_LOCK_NOT_HELD`) a result whose `metadata.worker_id` differs from the job's `locked_by`, and add an optional `attempt` field in contract 1.1. (2) Starlette spools the whole upload before the size check, so the reverse proxy must limit request bodies for `/api/v1/internal/` (a deployment requirement, see the Phase 4 document).
- **Email (B7):**
  - Two worker processes must run in production: the quotation worker (calculation, expiry, cleanup) and the email worker (quotation and order emails). Each claims only its own job types.
  - The confirmation token is created by the email job, not earlier. Each send attempt revokes the previous live token and issues a new one, so exactly one token is live. Only the SHA-256 digest is stored.
  - The confirm link is `APP_BASE_URL/confirm/{token}`. For a PDF above `EMAIL_MAX_ATTACHMENT_BYTES`, the email carries a signed download link instead: `GET /api/v1/downloads/quotations/{quotation_id}/pdf?expires=...&signature=...` (HMAC-SHA256 with `APP_SECRET_KEY`, valid `DOWNLOAD_LINK_TTL_MINUTES`, every failure is a plain 404). Its host is `API_PUBLIC_URL`, falling back to `APP_BASE_URL`.
  - In attachment mode the temporary PDF is deleted right after the provider accepts the message. In download mode it is kept until the link expires.
  - Delivery is at least once: a crash between the provider accepting a message and the log row being written causes a second email with a new token (the earlier token is revoked).
  - Quotation `failure_reason` values added: `EMAIL_PDF_MISSING`, `EMAIL_DELIVERY_FAILED`. An unsent quotation past its expiry becomes `EXPIRED` without sending.
  - The visibility of price-breakdown lines in the email is one function in the notifications module. All lines are shown until the business decides.
- **Orders and confirmation (B8):**
  - `GET /confirmations/{token}` is a read-only preview that needs only the token. `POST /confirmations/{token}` needs the token and the logged-in owner (a non-owner or unknown token gets the same generic 404). Both send `Referrer-Policy: no-referrer` and `Cache-Control: no-store`. Rate limit: `CONFIRMATION_RATE_LIMIT_PER_MINUTE` (default 20) per IP, in-process (single process).
  - Preview outcomes: unknown or malformed token 404; expired quotation 410 `QUOTATION_EXPIRED`; revoked token 410 `TOKEN_REVOKED`; an already confirmed quotation 200 with `can_confirm=false` and `reason=ALREADY_CONFIRMED`; any other status 404 (tokens do not reveal internal states).
  - Confirm outcomes: 200 with the order (also for a repeated request, even after expiry); 409 `INSUFFICIENT_STOCK` with the short materials in `details` and no order created; 409 `INVALID_STATUS`; 410 `QUOTATION_EXPIRED` (checked before `TOKEN_REVOKED`, so a swept quotation reports expiry; the rejection marks the quotation `EXPIRED` and revokes the token).
  - The transaction locks token, then quotation, then materials ordered by id. The email worker and the expiry job lock quotation then token, so the expiry job uses `SKIP LOCKED` and the confirmation retries up to 3 times if PostgreSQL chooses it as a deadlock victim.
  - The expiry job also revokes the live tokens of the quotations it expires. The quotation response carries `order_id` once an order exists.
  - Admin lifecycle: `PATCH /admin/orders/{id}/status` with `IN_PRODUCTION`, `COMPLETED` (consumes the reservations: `reserved_quantity` and `on_hand_quantity` both decrease) or `CANCELLED` (releases them). Illegal transitions return 409 `INVALID_STATUS`. Every change writes an `admin_audit_log` row (`ORDER_STATUS_CHANGED`).
  - Reconciliation (`reserved_quantity` against the sum of ACTIVE reservations) exists as `inventory.service.find_discrepancies`. Its admin report endpoint is part of B9.
  - Not built: the "10 failed token lookups per hour per IP" limit.
- **Admin API (B9):** all `/api/v1/admin/*` routes require `require_admin` (`401` unauthenticated, `403` for customers) and write `admin_audit_log` (`before_value`/`after_value`) in the same transaction as every write.
  - Prices (`POST /admin/prices`) and pricing parameters (`POST /admin/pricing-parameters`) are append-only (`effective_from`); `GET /admin/materials/{id}/prices` returns price history.
  - `PATCH /admin/inventory/{id}` row-locks the material and returns `409` if `on_hand < reserved_quantity`. `GET /admin/reports/stock-reconciliation` exposes `find_discrepancies`.
  - Production structure endpoints (`/admin/products/{id}/production`, `/admin/products/{id}/operations`, `/admin/operations/{id}`, `/admin/operation-dependencies`, `/admin/operations/{id}/materials`, `/admin/operation-materials/{id}`, `/admin/products/{id}/components`, `/admin/product-components/{id}`, `/admin/operations/{id}/component-inputs`) and parameter edits validate against B4 DAG rules (`V1`–`V8`) and formulas, rolling back invalid edits with field details.
  - `POST /admin/quotations/{id}/recalculate` accepts only `REQUIRES_REVIEW` quotations and enqueues `CALCULATE_QUOTATION` with an incremented run number.
  - `GET /admin/jobs` returns safe metadata only (no payloads, results, or tokens); `POST /admin/jobs/{id}/retry` resets `DEAD`/`FAILED` jobs to `PENDING`.
  - **F5 note:** the live backend `/openapi.json` is now the authoritative OpenAPI source for F5 (it includes the full B9 admin surface beyond `openapi-draft.yaml`). Run `OPENAPI_SOURCE=http://localhost:8000/openapi.json npm run api:generate` in `marketplace-frontend` before building F5.
- **Critical path tie-break (scheduler):** ties are broken by the lowest node key, where keys are ids, not names. The choice can change only the stage breakdown, never the total.

## Traceability check

Every path in the OpenAPI draft appears in the endpoint map above with a module and role. The source plan's §3.5 surface (auth, products, quotations, confirmations, admin) is covered, plus `/orders` (needed for order history), `/auth/me`, and the internal CAD endpoints required by the Windows worker design.
