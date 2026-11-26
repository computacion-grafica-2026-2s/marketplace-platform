# Phase 1c: Quotations, Orders, Reservations, Jobs and Email

DDL: [`schema.sql`](schema.sql). Previous parts: [core](01-erd-core.md), [BOM and DAG](02-bom-operations-dag.md). Lifecycles: [state machines](04-state-machines.md).

> **Validation status:** `schema.sql` was reviewed against this dictionary and **executed on PostgreSQL 16** (`psql -v ON_ERROR_STOP=1`). It creates 21 tables, 9 triggers and 67 indexes. A 13-case behavior test confirmed: case-insensitive unique email, `reserved <= on_hand`, `planned + missing = required`, snapshot immutability after `GENERATING_CAD` (including price), `quotation_materials` immutability after `SENT`, one order per quotation, unique job idempotency key, `PROCESSING` requires a lock, invalid status rejected, and `updated_at` trigger. It has not been tested on PostgreSQL 14 or 15.

## Full-schema ERD

```mermaid
erDiagram
    users ||--o{ quotations : "requests"
    users ||--o{ orders : "places"
    products ||--o{ quotations : "quoted product"
    quotations ||--o{ quotation_materials : "material snapshot"
    materials ||--o{ quotation_materials : "referenced"
    quotations ||--o{ confirmation_tokens : "email links"
    quotations ||--o| orders : "converted to (unique)"
    orders ||--o{ inventory_reservations : "reserves"
    materials ||--o{ inventory_reservations : "reserved"
    quotations ||--o{ jobs : "processing"
    orders ||--o{ jobs : "follow-up"
    jobs ||--o{ email_logs : "attempts"
    quotations ||--o{ email_logs : "about"
    orders ||--o{ email_logs : "about"

    quotations {
        uuid id PK
        uuid user_id FK
        uuid product_id FK
        text status
        jsonb configuration
        jsonb production_schedule_snapshot
        jsonb pricing_snapshot
        numeric total_price
        timestamptz expires_at
    }
    quotation_materials {
        uuid id PK
        uuid quotation_id FK
        uuid material_id FK
        numeric required_quantity
        numeric missing_quantity
        numeric unit_price
    }
    confirmation_tokens {
        uuid id PK
        uuid quotation_id FK
        bytea token_hash UK
        timestamptz used_at
    }
    orders {
        uuid id PK
        uuid quotation_id FK, UK
        uuid user_id FK
        text status
    }
    inventory_reservations {
        uuid id PK
        uuid order_id FK
        uuid material_id FK
        numeric quantity
        text status
    }
    jobs {
        uuid id PK
        text job_type
        text worker_type
        text status
        text idempotency_key UK
        jsonb payload
    }
    email_logs {
        uuid id PK
        uuid job_id FK
        text recipient
        text status
        text provider_message_id
    }
```

## Data dictionary

### `quotations`

| Column | Type | Null | Constraint | Purpose |
|---|---|---|---|---|
| id | UUID | no | PK | |
| user_id | UUID | no | FK RESTRICT | Owner. All customer reads filter on it |
| product_id | UUID | no | FK RESTRICT | |
| status | TEXT | no | 10 values, see [states](04-state-machines.md) | Lifecycle |
| configuration | JSONB | no | | Normalized, validated parameter values (snapshot) |
| destination | JSONB | no | | Address fields for the transport estimate (snapshot) |
| destination_country_code, destination_region_code | CHAR(2), TEXT | no, yes | | Transport lookup keys |
| production_schedule_snapshot | JSONB | yes | | Expanded DAG nodes, ES/EF, critical path, calendar |
| pricing_snapshot | JSONB | yes | | Price inputs, rule versions, breakdown, rounding |
| assumptions_snapshot | JSONB | yes | | Policy flags and assumptions used (A-xx values at that time) |
| procurement_duration ... transportation_duration | NUMERIC(8,2) | yes | | **Stage elapsed durations** for the email (see [scheduling](../phase2/02-scheduling-engine.md)). Derived from the graph, not summed |
| estimated_total_duration | NUMERIC(8,2) | yes | | Critical path length in working days |
| estimate_status | TEXT | no | `PENDING`, `AVAILABLE`, `UNAVAILABLE` | `UNAVAILABLE` when any needed duration is unknown |
| estimated_delivery_date | DATE | yes | required when `AVAILABLE` | |
| total_price | NUMERIC(18,2) | yes | `>= 0` | |
| currency | CHAR(3) | no | | A-02 |
| validity_days | INTEGER | no | `> 0` | Validity used (A-01) |
| expires_at | TIMESTAMPTZ | no | `> created_at` | Server-side expiry |
| failure_reason | TEXT | yes | | Safe, non-sensitive reason |
| created_at, updated_at, sent_at, completed_at | TIMESTAMPTZ | | | |

**Immutability:** after status reaches `GENERATING_CAD`, a trigger (`quotation_snapshot_guard`) rejects changes to the snapshot columns, price, currency, expiry and delivery date. The calculation writes everything while the status is `CALCULATING`.

### `quotation_materials`

One row per material per quotation. Snapshot columns (`material_code`, `material_name`, `unit`, `unit_price`) copy the values used. `stock_available_quantity` records the stock assumed at quote time. `planned_stock_quantity + missing_quantity = required_quantity` is a CHECK. `subtotal = required_quantity x unit_price`. Rows are immutable once the quotation leaves `PENDING`/`CALCULATING` (trigger). The informational stock numbers never change stock.

### `confirmation_tokens`

| Column | Purpose |
|---|---|
| token_hash | SHA-256 of a 256-bit random token. The raw token exists only in the email link |
| expires_at | Equals the quotation `expires_at` (D-06) |
| used_at | Set on first successful confirmation. A repeated POST returns the existing order (idempotent) |
| revoked_at | Set when a new token is issued (for example email resend). Partial unique index allows one live token per quotation |
| last_outcome | `CONFIRMED`, `REJECTED_EXPIRED`, `REJECTED_STOCK`, `REJECTED_STATUS`. Records the latest attempt, since no order exists after a rejection under A-06 |

### `orders`

`quotation_id` is **UNIQUE**: the database guarantees one order per quotation, which backs idempotent confirmation. Status values: `CONFIRMED`, `RESERVATION_FAILED` (alternate review policy only, D-07), `IN_PRODUCTION`, `COMPLETED`, `CANCELLED`.

### `inventory_reservations`

One row per (order, material) (unique). `quantity > 0`. Status `ACTIVE`, `RELEASED` (order cancelled), `CONSUMED` (production used the stock), `EXPIRED` (reserved for an order policy that times out, reserved for future use). Created only inside the confirmation transaction, together with the update of `materials.reserved_quantity`.

### `jobs`

| Column | Purpose |
|---|---|
| job_type | `CALCULATE_QUOTATION`, `GENERATE_CAD_PDF`, `SEND_QUOTATION_EMAIL`, `CLEANUP_TEMP_PDF`, `EXPIRE_QUOTATIONS`, `SEND_ORDER_CONFIRMATION_EMAIL` |
| worker_type | `BACKEND` or `CAD`. Workers claim only their type |
| quotation_id, order_id | Optional references |
| status | `PENDING`, `PROCESSING`, `SUCCEEDED`, `FAILED`, `DEAD` |
| idempotency_key | Unique. For example `calc:{quotation_id}:{run}`, so duplicate enqueue is harmless and a recalculation gets a new key |
| payload, result | JSONB. Payload follows the [job contracts](../phase3/03-cad-and-email-contracts.md). Result carries output such as the temporary PDF reference |
| attempts, max_attempts, available_at | Retry control and backoff scheduling |
| locked_at, locked_by | Claim ownership and stuck-job detection |
| last_error | Safe error text. No secrets or personal data |

### `email_logs`

One row per send attempt: recipient, message type, `delivery_mode` (`ATTACHMENT` or `DOWNLOAD_LINK`), status (`PENDING`, `ACCEPTED`, `FAILED`), `attempt` number, `provider_message_id`, `accepted_at`, `error_details`. `ACCEPTED` means the SMTP provider accepted the message. It does not prove inbox delivery.

## Constraint and index plan

| Need | Mechanism |
|---|---|
| Valid statuses | `CHECK` on every status column |
| Nonnegative stock, price, quantity | `CHECK >= 0`. Reservation quantity `> 0` |
| `reserved <= on_hand` | `CHECK` on `materials` |
| One order per quotation | `UNIQUE (quotation_id)` on `orders` |
| One reservation per material per order | `UNIQUE (order_id, material_id)` |
| Duplicate job enqueue | `UNIQUE (idempotency_key)` |
| One live token per quotation | Partial unique index on `confirmation_tokens (quotation_id) WHERE revoked_at IS NULL` |
| Job claim speed | Partial index `ix_jobs_claim (worker_type, available_at) WHERE status='PENDING'` |
| Stuck job recovery | Partial index `ix_jobs_stuck (locked_at) WHERE status='PROCESSING'` |
| Expiry sweep | Partial index `ix_quotations_expiry_open (expires_at) WHERE status IN ('SENT','SENDING_EMAIL')` |
| User history | `(user_id, created_at DESC)` on quotations and orders |
| FK lookups | An index on every foreign key column (see section 8 of `schema.sql`) |
| Case-insensitive unique email | Unique index on `lower(email)` |

## Transaction boundaries

| Operation | Single transaction contains | Isolation / locking |
|---|---|---|
| Create quotation | Validate configuration, insert `quotations` (`PENDING`), insert `CALCULATE_QUOTATION` job (outbox) | `READ COMMITTED` |
| Calculate | Set `CALCULATING`. Write `quotation_materials`, snapshots, price, schedule. Set `GENERATING_CAD`. Insert `GENERATE_CAD_PDF` job | One transaction, so the snapshot and the next job commit together |
| CAD result | Store result on the job, set `GENERATING_PDF`, then `SENDING_EMAIL`, insert `SEND_QUOTATION_EMAIL` job | One transaction |
| Prepare email | Revoke any live token, insert a new `confirmation_tokens` row (hash only), keep the raw token in memory for this attempt | Short transaction before the SMTP call. Each retry issues a fresh token, so the raw token is never stored |
| Email result | Insert `email_logs` row. On acceptance set `SENT` and insert `CLEANUP_TEMP_PDF` job | One transaction. The SMTP call is outside any transaction |
| Confirm order | Lock token and quotation, lock materials in id order, check stock, update `reserved_quantity`, insert order and reservations, mark quotation `ACCEPTED`, insert follow-up job | `READ COMMITTED` plus `SELECT ... FOR UPDATE`. See [confirmation spec](../phase2/03-confirmation-and-reservation.md) |
| Job claim | `SELECT ... FOR UPDATE SKIP LOCKED`, set `PROCESSING` | Committed before work starts |

## Seed-data strategy

- **Seed scripts** (idempotent upsert by `code`) create: the four `SELLABLE` products, `COMPONENT` products (table, chair and placeholders), their parameters, components, operations, dependencies, materials with placeholder stock and lead times, placeholder pricing parameters (value 0), and `transport_rates` rows for placeholder destinations.
- Seed data is split into **reference data** (statuses, roles, operation types: part of migrations) and **sample data** (products and stock: dev and test only, labeled `PLACEHOLDER`).
- An admin user is created from environment variables on first start in development only. Production creates the admin through a one-off command.
- Seed data passes the same DAG and formula validators as admin edits. A test fails the build if the seed data is invalid.
- Real values replace placeholders through admin endpoints, which write `admin_audit_log` entries.

## Review notes

- Every column in the dictionary exists in `schema.sql`. Where the source plan lists `provider` references, they are deferred (source plan §1.3).
- `quotation_documents` is intentionally absent: PDFs are temporary.
