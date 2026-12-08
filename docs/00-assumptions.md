# Assumptions and Open Business Rules Register

The source plan (section 11) lists business rules that must come from the business owner rather than be invented. Until supplied, the design uses the defaults below. **Every default is configurable** (settings table, environment variable or admin-maintained data) and flagged "to confirm".

| ID | Source §11 item | Default used in this design | Where it is configured | Owner | To confirm |
|---|---|---|---|---|---|
| A-01 | 1. Quotation validity | 7 days, counted from quotation creation (`expires_at = created_at + validity`) | `QUOTATION_VALIDITY_DAYS` env, copied into the quotation at creation | Business owner | Yes |
| A-02 | 2. Currency | One configurable ISO 4217 currency (placeholder `USD`), stored on every quotation | `DEFAULT_CURRENCY` env | Business owner | Yes |
| A-03 | 2. Tax, margin, overhead, rounding | **No values invented.** Pricing structure exists with zero-valued placeholder parameters. Rounding: half-up to 2 decimals on the final total only | `pricing_parameters` table | Business owner | Yes |
| A-04 | 3. Working calendar | Monday to Friday working days, no holidays | `WORKING_DAYS` setting, `holidays` list (empty) | Business owner | Yes |
| A-05 | 4. Stock location model | Single global stock location. `materials.on_hand_quantity` and `reserved_quantity` | Schema | Business owner | Yes |
| A-06 | 5. Stock discrepancy at confirmation | Reject the whole confirmation, create no order, ask for a refreshed quotation | `CONFIRMATION_SHORTFALL_POLICY=REJECT` | Business owner | Yes |
| A-07 | 6. Transportation estimate | Admin-maintained table keyed by destination country (and optional region): duration in working days and price. Missing row means "estimate unavailable" | `transport_rates` table | Business owner | Yes |
| A-08 | 7. Order after confirmation | Order is created immediately as `CONFIRMED`, with no admin review | `CONFIRMATION_REQUIRES_REVIEW=false` | Business owner | Yes |
| A-09 | 8. Email provider and sender domain | `EmailSender` interface ([ADR-002](adr/0002-email-sender-interface.md)). Local development: SMTP to Mailpit. Deployed (Railway Free plan blocks SMTP): Brevo HTTP API ([ADR-003](adr/0003-brevo-http-api-in-production.md)) with a verified sender. Production needs a sender domain with SPF, DKIM and DMARC; the team has none yet | `EMAIL_*` env | Business owner / ops | Yes |
| A-10 | 8. Attachment limit | Treat 10 MB as the working limit. Above it, send a short-lived download link instead | `EMAIL_MAX_ATTACHMENT_BYTES` | Ops | Yes |
| A-11 | 9. Inventor versions and templates | Unknown. Real worker is deferred. A mock worker implements the job contract. **Replaced for products with a model by [ADR-004](adr/0004-prebuilt-3d-catalog.md):** no Inventor is used. The mock worker and contract stay for products without a model | `docs/phase3/cad-contract/` | CAD owner | Yes |

## Project requirements stated by the owner

| ID | Requirement | Applied in |
|---|---|---|
| R-01 | **All GitHub repositories live inside a single GitHub organization** (`marketplace-platform`, `marketplace-frontend`, `marketplace-backend`, `marketplace-cad-worker`). No repository is created under a personal account | [Phase 4](phase4/01-repositories-and-operations.md) |

## Design-level assumptions (made by this document set)

| ID | Assumption | Reason |
|---|---|---|
| D-01 | Operation durations are stored in working days (`NUMERIC`, `NULL` = unknown). No hour/day unit conversion in the first version | Keeps the scheduler simple. Unit handling can be added later |
| D-02 | Quantity of a component multiplies material demand but **not** duration (manufacturing capacity is unconstrained) | Source plan §2.4 initial assumptions |
| D-03 | `PROCUREMENT` activities are generated per quotation from missing material and lead time. They are not stored as predefined operations | Procurement depends on stock at quotation time |
| D-04 | One procurement task per material, sized to the aggregated missing quantity, and it precedes every operation that consumes that material | Conservative and simple. Avoids double counting |
| D-05 | The CAD worker returns the PDF to the backend through an authenticated internal upload endpoint. The backend holds it in a temporary directory. Still true for the mock worker. Prebuilt catalog PDFs are downloaded from the bucket to a temporary directory instead ([ADR-004](adr/0004-prebuilt-3d-catalog.md)) | The Windows worker and Linux backend share no filesystem |
| D-06 | The confirmation token is valid until the quotation's `expires_at` | One expiry concept for the customer |
| D-07 | `RESERVATION_FAILED` exists as an order status only for the alternate review policy. With A-06 and A-08 defaults, no order row is created on shortfall | Source plan lists the status. The default policy does not need it |
| D-09 | Confirming an order (POST) requires the valid token **and** a logged-in session of the quotation's owner. The GET preview needs only the token | Defense in depth against forwarded or leaked email links. Business may relax it |
| D-10 | Customers cannot cancel orders in the first release. Cancellation is an admin action | Not specified by the source plan |
| D-11 | The 3D catalog has one product per template, and the options a customer picks are ENUM parameters (music box: 15 combinations, exterior furniture: 36). Other groups: interior furniture and drone chassis are still undefined. Free-form parameters are out of scope ([contract](phase5/01-model-catalog-contract.md), [ADR-004](adr/0004-prebuilt-3d-catalog.md)) | Keeps the catalog finite so it can be generated ahead of time. The owner may veto it |
| D-08 | All product data (parameters, BOM, durations, prices, stock) in the docs is illustrative placeholder data | Real values are not available |

## Section 11 coverage check

Items 1 through 9 of the source plan §11 map to A-01 to A-11 above (item 2 splits into A-02 and A-03, item 8 into A-09 and A-10). No item is missing.
