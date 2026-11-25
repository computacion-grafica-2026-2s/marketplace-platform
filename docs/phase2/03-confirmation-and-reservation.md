# Phase 2c: Order Confirmation and Atomic Reservation

Schema: [`schema.sql`](../phase1/schema.sql). States: [state machines](../phase1/04-state-machines.md). API: [API summary](../phase3/02-api-summary.md).

## Principles

- Stock is reserved **only** here, never at quotation time.
- Confirmation is **all or nothing** and **idempotent**.
- Expiry is checked on every confirmation, independent of any sweep job.
- A GET never changes state. Only the explicit POST confirms, so email scanners that follow links cannot reserve stock.

## Customer interaction

1. The email link points to the frontend page `APP_BASE_URL/confirm/{token}`.
2. The page calls `GET /api/v1/confirmations/{token}` to show a **preview** (product, configuration summary, price, expiry, delivery estimate, current validity). No state change.
3. The customer presses **Confirm**. The page calls `POST /api/v1/confirmations/{token}`.
4. The response is either the order, or a clear rejection reason.

The token is 256-bit random, URL-safe. Only its SHA-256 hash is stored (`confirmation_tokens.token_hash`). Lookup hashes the presented token and compares with a constant-time-safe index lookup. Rate limiting applies to both endpoints.

Does the customer need to be logged in? The token alone identifies the quotation. As a defense in depth, the preview works with the token only, and the POST requires either the token alone (default, email link is the credential) or the token plus an authenticated session whose `user_id` matches the quotation owner. **Default: token plus matching session**, so the customer logs in first if not already (open question for the business, recorded under A-08).

## Transaction specification

Isolation: `READ COMMITTED` with explicit row locks. Deadlock avoidance: always lock rows in the same order (token, quotation, then materials sorted by `id`).

```text
BEGIN;

1. token := SELECT * FROM confirmation_tokens
            WHERE token_hash = sha256(:token) FOR UPDATE;
   if none                       -> ROLLBACK, 404 (generic, no hint)

2. q := SELECT * FROM quotations WHERE id = token.quotation_id FOR UPDATE;
   if session user present and q.user_id <> session.user_id -> ROLLBACK, 404   # ownership

3. existing := SELECT * FROM orders WHERE quotation_id = q.id;
   if existing                   -> COMMIT, 200 return existing order           # idempotent repeat

4. if token.revoked_at is not null           -> 410 TOKEN_REVOKED
   if now() >= q.expires_at (or token.expires_at):
        UPDATE quotations SET status='EXPIRED' WHERE status IN ('SENT','SENDING_EMAIL')
        UPDATE token SET last_outcome='REJECTED_EXPIRED'
        COMMIT, 410 QUOTATION_EXPIRED
   if q.status <> 'SENT'         -> last_outcome='REJECTED_STATUS', COMMIT, 409 INVALID_STATUS

5. rows := SELECT * FROM quotation_materials WHERE quotation_id = q.id;
   mats := SELECT * FROM materials WHERE id IN (rows.material_id)
           ORDER BY id FOR UPDATE;                                  # deterministic order

6. for each r in rows with r.required_quantity > 0:
       if mats[r.material_id].on_hand_quantity - mats[...].reserved_quantity < r.required_quantity:
            shortfall.append(r)
   if shortfall (policy A-06 = REJECT):
        UPDATE token SET last_outcome='REJECTED_STOCK'
        COMMIT, 409 INSUFFICIENT_STOCK  (response lists materials; asks for a refreshed quotation)
        # no partial reservation, no order row

7. INSERT orders (quotation_id, user_id, status='CONFIRMED', confirmed_at=now())
   for each r: 
       UPDATE materials SET reserved_quantity = reserved_quantity + r.required_quantity WHERE id = r.material_id
       INSERT inventory_reservations (order_id, material_id, quantity, status='ACTIVE')
8. UPDATE quotations SET status='ACCEPTED', completed_at=now() WHERE id = q.id
9. UPDATE confirmation_tokens SET used_at=now(), last_outcome='CONFIRMED'
10. INSERT jobs (SEND_ORDER_CONFIRMATION_EMAIL, idempotency_key='order-email:' || order.id)
COMMIT;
```

Rejections commit only the small status updates (token outcome, expiry marking). Reservation writes and the order are in the same transaction as the stock changes. If any statement fails the whole transaction rolls back.

**Required quantity at confirmation** is the quantity from the quotation snapshot (`required_quantity`), not recalculated from current prices. **Stock is rechecked live** (step 6). Prices and schedule are not recalculated: the customer is accepting the quoted offer.

## Idempotency and concurrency

| Mechanism | Prevents |
|---|---|
| `orders.quotation_id UNIQUE` | Two orders for one quotation, even if locking were bypassed |
| `inventory_reservations UNIQUE (order_id, material_id)` | Duplicate reservation rows |
| `FOR UPDATE` on token then quotation | Two simultaneous confirmations of the same quotation serialize. The second sees the order (step 3) and returns it |
| `FOR UPDATE` on materials in id order | Two orders for different quotations cannot over-reserve the same material. No deadlock because lock order is fixed |
| `CHECK (reserved_quantity <= on_hand_quantity)` | Last line of defense against over-reservation |
| Unique job `idempotency_key` | Duplicate follow-up emails |

Repeated clicks return `200` with the same order and no extra rows.

## Scenario matrix (tests to implement)

| # | Scenario | Expected |
|---|---|---|
| C1 | Happy path | Order `CONFIRMED`, reservations `ACTIVE`, `reserved_quantity` increased by exact amounts, quotation `ACCEPTED` |
| C2 | Double click (sequential) | Same order returned, one order row, no second reservation, stock changed once |
| C3 | Two simultaneous confirmations of one quotation | Exactly one order. The loser returns the same order |
| C4 | Two quotations competing for the last stock | One order. The other gets `INSUFFICIENT_STOCK`, no partial reservation, stock never negative |
| C5 | Expired quotation | `QUOTATION_EXPIRED`, no order, no stock change, status `EXPIRED` |
| C6 | Expiry boundary during processing | Decided by `now()` at step 4. After the check passes the transaction completes (the lock prevents the sweep job racing) |
| C7 | Stock reduced by admin after quotation | `INSUFFICIENT_STOCK`, ask for a refreshed quotation |
| C8 | One of several materials short | Whole confirmation rejected. No material reserved |
| C9 | Wrong user | 404, no information about the quotation |
| C10 | Revoked or unknown token | 410 or 404 with no detail |
| C11 | GET preview called repeatedly (scanner) | No state change, no stock change |
| C12 | Failure after step 7 (simulated error) | Full rollback. No order, no reservation, stock unchanged |
| C13 | Quotation not in `SENT` (for example `FAILED`) | `INVALID_STATUS` |

A reconciliation check (admin report and test): for each material, `reserved_quantity = SUM(quantity) of ACTIVE reservations`.

## Alternate policies (not default)

- **Review on shortfall (A-06 alternative):** create the order as `RESERVATION_FAILED` without reservations and route it to admins. Requires the extra `RESERVATION_FAILED` transitions already in the order state machine.
- **Review on every order (A-08 alternative):** create orders as pending admin approval before reserving.

Neither is implemented in the first release.
