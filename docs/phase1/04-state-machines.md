# Phase 1d: State Machines

Statuses match the `CHECK` constraints in [`schema.sql`](schema.sql). Terminal states have no outgoing arrows.

## Quotation

```mermaid
stateDiagram-v2
    [*] --> PENDING: customer submits valid configuration
    PENDING --> CALCULATING: calculation job claimed
    CALCULATING --> GENERATING_CAD: price, schedule, materials saved
    CALCULATING --> FAILED: invalid formula, cycle, unrecoverable error
    CALCULATING --> REQUIRES_REVIEW: estimate unavailable and no admin fallback
    GENERATING_CAD --> GENERATING_PDF: CAD job claimed by worker
    GENERATING_CAD --> FAILED: CAD job dead after retries
    GENERATING_PDF --> SENDING_EMAIL: PDF received by backend
    GENERATING_PDF --> FAILED: CAD job dead after retries
    SENDING_EMAIL --> SENT: provider accepted email
    SENDING_EMAIL --> FAILED: email dead after retries
    SENT --> ACCEPTED: customer confirms, stock reserved
    SENT --> EXPIRED: expires_at passed
    SENDING_EMAIL --> EXPIRED: expires_at passed before send
    REQUIRES_REVIEW --> CALCULATING: admin supplies data, recalculation
    ACCEPTED --> [*]
    EXPIRED --> [*]
    FAILED --> [*]
```

| From | To | Trigger | Guard | Side effects | Actor |
|---|---|---|---|---|---|
| (new) | PENDING | `POST /quotations` | Configuration valid, user active | Insert quotation, `CALCULATE_QUOTATION` job | Customer |
| PENDING | CALCULATING | Job claim | | | Backend worker |
| CALCULATING | GENERATING_CAD | Calculation done | All calculations valid | Insert `quotation_materials`, snapshots, `GENERATE_CAD_PDF` job | Backend worker |
| CALCULATING | FAILED | Error | Non-retryable | `failure_reason` set | Backend worker |
| CALCULATING | REQUIRES_REVIEW | Unknown estimate | No fallback configured | Admin notified in operations view | Backend worker |
| REQUIRES_REVIEW | CALCULATING | Admin retry | Data fixed | New calculation job | Admin |
| GENERATING_CAD | GENERATING_PDF | CAD job claimed | | | CAD worker |
| GENERATING_PDF | SENDING_EMAIL | CAD result success | PDF stored in temp area | Job result holds temp PDF reference. `SEND_QUOTATION_EMAIL` job (the email job issues the token) | Backend |
| GENERATING_CAD / GENERATING_PDF | FAILED | CAD job `DEAD` | | `failure_reason` | Backend |
| SENDING_EMAIL | SENT | Provider accepts | | `email_logs` ACCEPTED, `sent_at`, `CLEANUP_TEMP_PDF` job | Email worker |
| SENDING_EMAIL | FAILED | Email job `DEAD` | | `CLEANUP_TEMP_PDF` still scheduled | Backend |
| SENT | ACCEPTED | `POST /confirmations/{token}` | Token valid, unexpired, stock sufficient | Order and reservations created | Customer |
| SENT, SENDING_EMAIL | EXPIRED | Expiry sweep or confirmation attempt | `now() >= expires_at` | Token revoked | System |

Every confirmation checks `expires_at` itself. The sweep job `EXPIRE_QUOTATIONS` only tidies statuses.

## Order

```mermaid
stateDiagram-v2
    [*] --> CONFIRMED: reservation succeeded (default policy A-08)
    [*] --> RESERVATION_FAILED: only with the review policy variant (D-07)
    RESERVATION_FAILED --> CANCELLED: admin rejects
    RESERVATION_FAILED --> CONFIRMED: admin resolves stock
    CONFIRMED --> IN_PRODUCTION: admin starts production
    CONFIRMED --> CANCELLED: admin or customer cancels
    IN_PRODUCTION --> COMPLETED: production finished
    IN_PRODUCTION --> CANCELLED: admin cancels
    COMPLETED --> [*]
    CANCELLED --> [*]
```

| From | To | Trigger | Guard | Side effects | Actor |
|---|---|---|---|---|---|
| (new) | CONFIRMED | Confirmation transaction | All materials reserved | Reservations ACTIVE | Customer |
| CONFIRMED | IN_PRODUCTION | Admin action | | Reservations remain ACTIVE | Admin |
| IN_PRODUCTION | COMPLETED | Admin action | | Reservations to CONSUMED, `on_hand` and `reserved` decremented | Admin |
| CONFIRMED, IN_PRODUCTION | CANCELLED | Cancel | Not completed | Reservations to RELEASED, `reserved` decremented | Admin (customer cancel is a business decision, not in scope) |

Under the default policy (A-06, A-08) a stock shortfall creates **no order**, so `RESERVATION_FAILED` is never entered.

## Inventory reservation

```mermaid
stateDiagram-v2
    [*] --> ACTIVE: created in confirmation transaction
    ACTIVE --> RELEASED: order cancelled
    ACTIVE --> CONSUMED: order completed
    ACTIVE --> EXPIRED: reserved for a future reservation-timeout policy
    RELEASED --> [*]
    CONSUMED --> [*]
    EXPIRED --> [*]
```

| From | To | Trigger | Stock effect |
|---|---|---|---|
| (new) | ACTIVE | Confirmation | `reserved_quantity += quantity` |
| ACTIVE | RELEASED | Order cancelled | `reserved_quantity -= quantity` |
| ACTIVE | CONSUMED | Order completed | `reserved_quantity -= quantity`, `on_hand_quantity -= quantity` |
| ACTIVE | EXPIRED | Future timeout policy | `reserved_quantity -= quantity` |

`EXPIRED` is allowed by the schema but not used in the first release.

## Job

```mermaid
stateDiagram-v2
    [*] --> PENDING: enqueued
    PENDING --> PROCESSING: claimed (SKIP LOCKED)
    PROCESSING --> SUCCEEDED: handler finished
    PROCESSING --> PENDING: retryable failure, available_at in the future
    PROCESSING --> FAILED: non-retryable failure
    PROCESSING --> PENDING: lock timeout recovery
    PROCESSING --> DEAD: attempts reached max_attempts
    FAILED --> DEAD: recorded as final
    SUCCEEDED --> [*]
    DEAD --> [*]
```

| From | To | Trigger | Guard | Side effects |
|---|---|---|---|---|
| PENDING | PROCESSING | Worker claim | `available_at <= now()`, matching `worker_type` | `attempts += 1`, `locked_at`, `locked_by` |
| PROCESSING | SUCCEEDED | Handler success | | `completed_at`, `result` |
| PROCESSING | PENDING | Retryable error | `attempts < max_attempts` | `available_at = now() + backoff`, `last_error`, lock cleared |
| PROCESSING | PENDING | Stuck recovery | `locked_at < now() - lock_timeout` | Lock cleared. Handlers are idempotent |
| PROCESSING | DEAD | Retryable error | `attempts >= max_attempts` | `last_error`, operations alert, parent quotation moves to `FAILED` where applicable |
| PROCESSING | FAILED | Non-retryable error | | `last_error`. Then treated as final (`DEAD`) by the coordinator, which updates the parent record |

## Consistency checklist

- [x] Quotation statuses: PENDING, CALCULATING, GENERATING_CAD, GENERATING_PDF, SENDING_EMAIL, SENT, ACCEPTED, EXPIRED, FAILED, REQUIRES_REVIEW (10 of 10 appear).
- [x] Order statuses: CONFIRMED, RESERVATION_FAILED, IN_PRODUCTION, COMPLETED, CANCELLED (5 of 5).
- [x] Reservation statuses: ACTIVE, RELEASED, CONSUMED, EXPIRED (4 of 4).
- [x] Job statuses: PENDING, PROCESSING, SUCCEEDED, FAILED, DEAD (5 of 5).
- [x] Every non-terminal state has an exit. Terminals: ACCEPTED, EXPIRED, FAILED (quotation), COMPLETED, CANCELLED (order), RELEASED, CONSUMED, EXPIRED (reservation), SUCCEEDED, DEAD (job).
