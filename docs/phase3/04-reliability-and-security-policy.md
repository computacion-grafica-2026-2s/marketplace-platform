# Phase 3d: Error, Retry, Idempotency and Security Policy

Related: [workflow and job queue](01-backend-architecture.md), [confirmation spec](../phase2/03-confirmation-and-reservation.md), [CAD and email contracts](03-cad-and-email-contracts.md).

## Retry and backoff (per job type)

Next attempt time: `available_at = now() + min(cap, base * 2^(attempt-1)) + jitter(0..10%)`. Values are starting points and configurable.

| Job type | Worker | max_attempts | Base | Cap | Retryable errors | Final failure effect |
|---|---|---|---|---|---|---|
| `CALCULATE_QUOTATION` | backend | 3 | 30 s | 5 min | Database or transient errors only | Quotation `FAILED`. Data errors (formula, cycle, missing price) are **not** retried |
| `GENERATE_CAD_PDF` | CAD | 3 | 1 min | 10 min | `INVENTOR_UNAVAILABLE`, `TIMEOUT`, `EXPORT_FAILED` | Quotation `FAILED` with a safe message |
| `SEND_QUOTATION_EMAIL` | backend | 6 | 1 min | 1 h | Timeouts, SMTP 4xx, connection errors | Quotation `FAILED`, PDF retained until retention timeout, then removed |
| `SEND_ORDER_CONFIRMATION_EMAIL` | backend | 6 | 1 min | 1 h | Same | Order stays `CONFIRMED`. Alert to admins. Email can be resent manually |
| `CLEANUP_TEMP_PDF` | backend | 5 | 5 min | 1 h | Filesystem errors | Alert. Sweep removes the file later |
| `EXPIRE_QUOTATIONS` | backend | n/a | scheduled every 5 min | | | Next scheduled run |

- **Permanent errors** skip retries: `UNKNOWN_TEMPLATE`, `INVALID_PARAMETER`, `INVALID_GEOMETRY`, SMTP 5xx or an invalid recipient.
- **Stuck jobs:** `PROCESSING` longer than `lock_timeout` (default 10 minutes, 30 minutes for CAD) is returned to `PENDING` by the recovery query. A CAD worker heartbeat extends the lock.
- **Dead jobs** appear in `/admin/jobs` and raise an alert.

## Idempotency keys

| Operation | Key or guard | Effect of a repeat |
|---|---|---|
| Create quotation job | `calc:{quotation_id}:{run}` (UNIQUE). `run` starts at 1 and increases on each admin recalculation | No duplicate job for the same run. A recalculation gets a new key |
| CAD job | `cad:{quotation_id}:{run}` | One CAD generation per calculation run |
| Email job | `email:{quotation_id}:{run}` | One email chain per run. Handler checks the `SENT` status first |
| Order confirmation | `orders.quotation_id UNIQUE` and locking | Same order returned. No second reservation |
| Order email | `order-email:{order_id}` | One email |
| CAD result upload | Job id | Same result: 200. Conflicting result: 409 |
| Quotation creation by the client | Optional `Idempotency-Key` header, stored per user for 24 hours | Same quotation returned for a retried POST |

All handlers must be safe to run twice. A handler checks the current state of the target row before acting.

## Security controls

| Area | Control |
|---|---|
| Passwords | Argon2id (preferred) or bcrypt with a work factor tuned for about 250 ms. Minimum length 12. No composition rules. Never logged |
| Sessions | Short-lived access token (15 min). Rotating refresh token in an HttpOnly, Secure, SameSite cookie, stored hashed server-side and revocable. Logout revokes |
| Password recovery | Single-use, expiring token (30 min), stored hashed, generic response that does not reveal whether the email exists |
| Authorization | Role check (`CUSTOMER`, `ADMIN`) via dependency on every router. Ownership enforced in repository queries. Foreign ids return 404 |
| Confirmation tokens | 256-bit random, stored as SHA-256, scoped to one quotation, expire with the quotation, revoked when reissued, never logged, `Referrer-Policy: no-referrer` |
| Input | Pydantic validation at every boundary, unknown fields rejected, server-side configuration validation, length limits on address fields |
| SQL | SQLAlchemy parameterized access only. No string-built SQL |
| Formulas | Custom parser. No `eval`, no arbitrary code |
| Pricing and quantities | Always computed server-side. The client sends only configuration and destination |
| Secrets | Environment variables or a secret manager. Never in code, images or logs. `.env` ignored by Git |
| Transport | HTTPS in production. HSTS. CORS limited to the frontend origin |
| Rate limiting | Auth, confirmation, quotation creation (limits in the [API summary](02-api-summary.md)) |
| Logging | Structured, with correlation ids. **Never** log passwords, tokens, raw confirmation links, SMTP credentials, full addresses or PDF contents. Redact token path segments |
| Admin audit | Every admin write inserts an `admin_audit_log` row with before and after values |
| CAD worker | Separate credential, internal endpoints on a private network, template allowlist on the worker, per-job work directory, no path input from the API |
| Database | Not exposed publicly. Application role without superuser rights. Separate restricted role for any worker with direct access |
| Backups | Daily PostgreSQL backups with tested restore (see [operations doc](../phase4/01-repositories-and-operations.md)) |

## Traceability: source plan §3.10 to controls

| §3.10 requirement | Control and where it is enforced |
|---|---|
| Ownership checks on customer resources | Repository filter by `user_id`, 404 on foreign ids ([API summary](02-api-summary.md)) |
| Admin routes protected by role | Role dependency on `/admin/*`, matrix in the API summary |
| Secure password hashing | Argon2id or bcrypt policy above |
| HTTPS | Transport row above, deployment notes |
| Server-side configuration validation | `configuration` module, parameter type system ([Phase 1a](../phase1/01-erd-core.md)) |
| Parameterized database access | SQLAlchemy only |
| Rate-limit auth and confirmation | Limits in the API summary |
| Idempotent confirmation and jobs | `orders.quotation_id UNIQUE`, job `idempotency_key UNIQUE`, handler checks |
| Secure, expiring confirmation tokens | Token policy above and `confirmation_tokens` table |
| No secrets or sensitive data in job logs | Logging row above, payloads hold references only |
| No untrusted prices or material requirements | `QuotationCreate` has no price or quantity fields, extra fields rejected |
| Validate address fields | `Destination` schema limits, server-side country code check |

## Failure behavior summary

| Failure | Behavior |
|---|---|
| Calculation error (data) | Quotation `FAILED`, safe reason, admin sees detail in job `last_error` |
| Unknown estimate | `REQUIRES_REVIEW`, admin fixes data and recalculates |
| CAD down | Retries with backoff, then `FAILED`. Customer can resubmit |
| Email provider down | Retries, PDF retained, then `FAILED` after exhaustion |
| Worker crash mid-job | Lock timeout returns the job to `PENDING`. Idempotent handler reruns |
| Database failure during confirmation | Transaction rolls back. The client may repeat the POST safely |
