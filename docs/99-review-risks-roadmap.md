# Consistency Review, Risks, Roadmap and Approval Checklist

## 1. Consistency review results

Checks run across the document set:

| Check | Result |
|---|---|
| Relative links between docs resolve | Pass (this file was the last missing target) |
| All 10 quotation statuses in `schema.sql` appear in the [state machine](phase1/04-state-machines.md) | Pass |
| All 6 job types in `schema.sql` appear in the docs and in the workflow tables | Pass |
| Order, reservation and job statuses match their diagrams | Pass (reviewed by hand) |
| OpenAPI draft parses and every `$ref` resolves | Pass. Not run through a dedicated OpenAPI linter |
| JSON Schemas are valid and the 11 examples (4 valid, 7 invalid) behave as expected | Pass |
| Compose file passes `docker compose config` | Pass |
| Every documented environment variable exists in an example file | Pass (38 of 38) |
| `schema.sql` executes on PostgreSQL | Pass on PostgreSQL 16: 21 tables, 9 triggers, 67 indexes, 13 constraint and trigger behavior tests |
| Mermaid diagrams render | **Not verified.** Reviewed by eye only |

### Inconsistencies found and fixed during the review

1. Confirmation token creation was placed in the CAD-result transaction, but only the hash is stored and the raw token is needed in the email. It is now created by the email job (new token per send attempt, old one revoked).
2. The BOM doc exposed a `qty` formula variable while the requirements doc multiplied by multiplicity. The engine now multiplies once and formulas describe one unit.
3. Job idempotency keys would have blocked an admin recalculation. Keys now carry a run counter.
4. The source plan stores `PROCUREMENT` as an operation type. This design generates procurement per quotation instead (D-03), so the stored types are four. Documented in the BOM doc.
5. Confirmation requires the owner's session as well as the token (D-09). The API summary, OpenAPI draft and confirmation spec all state this.

### Known open points (need a decision, not a fix)

- Which pricing lines the customer sees in the email (business).
- Whether an expired-but-unsent quotation (`SENDING_EMAIL` to `EXPIRED`) should instead extend its validity from the send time (A-01 counts from creation).
- Whether the CAD worker uses the internal HTTP API (this design) or direct database access (source plan option). Candidate for ADR-003.
- Whether customers may cancel orders (D-10).

## 2. Risk register

| ID | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R1 | **Inventor automation proves unreliable** (COM stability, licensing, unattended use, crashes) | High | High | Contract-first design and a mock worker. A feasibility spike (stage 0) before committing to Python/COM or C#. Timeouts, process kill and restart, isolated work copies. **Replaced by [ADR-004](adr/0004-prebuilt-3d-catalog.md):** models are generated at build time, with no Inventor |
| R2 | Pricing and costing rules are not defined by the business | High | High | Pricing structure and audit trail only. No invented rates. `pricing_configured` flag. Business sign-off before launch (A-03) |
| R3 | Unknown lead times and transport rates produce unusable estimates | Medium | Medium | Explicit `UNAVAILABLE` state, optional admin fallbacks, `REQUIRES_REVIEW` queue |
| R4 | Over-reservation or duplicate orders under concurrency | Low (by design) | High | Row locks in fixed order, unique constraints, CHECK constraints, concurrency tests (C1 to C13) |
| R5 | Email deliverability (spam folder, no SPF or DKIM) | Medium | Medium | SMTP behind an interface, verified sender domain with SPF, DKIM and DMARC, Mailpit for development, provider choice open (A-09) |
| R6 | Email scanners or forwarded links trigger or misuse confirmation | Medium | High | GET is read-only, POST needs the owner's session and token, hashed single-use tokens |
| R7 | Stock data drifts from reservations | Medium | Medium | Reconciliation query and monitoring check, all stock writes in audited transactions |
| R8 | Placeholder data leaks into production | Medium | High | Placeholder labels, seed split into reference and sample data, launch checklist item to replace them |
| R9 | PostgreSQL queue limits or stuck jobs | Low | Medium | `SKIP LOCKED`, stuck-job recovery, retry limits, dead-job monitoring. Revisit only if load demands |
| R10 | Schema draft drifts from the Alembic migrations or fails on another PostgreSQL version | Low | Low | Schema verified on PostgreSQL 16. CI applies `schema.sql` to an empty PostgreSQL and checks migration drift once the backend exists |
| R11 | Personal data (addresses, emails) retained too long | Medium | Medium | Retention decision for `jobs`, `email_logs` and destinations. No personal data in job payloads or logs |
| R12 | Temporary PDF disk growth or exposure | Low | Medium | Random names, private directory, retention sweep, orphan cleanup |
| R13 | Estimate treated as a delivery commitment | Medium | Medium | Disclaimer in email and API (`estimate_disclaimer`), transport described as an approximation |

## 3. Implementation backlog (ordered, per repository)

Follows the source plan's stages 0 to 8. The **mock CAD worker comes first**, and the real Inventor worker is a separate later spike.

| Order | Stage | Repository | Work item | Exit criterion |
|---|---|---|---|---|
| 1 | Org setup | GitHub | Create the organization, four repositories, teams, branch protection (R-01) | All repos exist inside the organization with protection on `main` |
| 2 | 1 Foundation | platform | Commit this design package, CI for links, compose and schema | Docs merged, CI green |
| 3 | 1 | backend | Project skeleton, Pydantic settings, database module, Alembic initial migration from `schema.sql`, health endpoint, CI with PostgreSQL | Migration applies and `alembic check` is clean |
| 4 | 1 | backend | Authentication, users, roles, rate limiting | Register, login, refresh and logout work with tests |
| 5 | 1 | frontend | Next.js skeleton, auth pages, generated API client | Login works against the backend |
| 6 | 2 Catalog | backend | Products, parameters, configuration validation, seed data with placeholders | Validated configurations accepted, bad ones rejected |
| 7 | 2 | frontend | Dashboard (four products), parameter-driven configurator | A configuration can be validated from the UI |
| 8 | 3 Planning | backend | Materials, BOM expansion, formula parser, aggregation, DAG validator, CPM scheduler, calendar | Test scenarios 1 to 15 from the [scheduling spec](phase2/02-scheduling-engine.md) pass |
| 9 | 4 Quotation | backend | Pricing module, snapshots, quotation creation with outbox job, calculation worker, status endpoint | Reproducible quotation, immutability tests pass |
| 10 | 5 CAD pipeline | cad-worker | Mock worker, contract tests, internal claim and result endpoints in the backend, temporary PDF handling | A submitted configuration produces a placeholder PDF |
| 11 | 6 Email | backend | `EmailSender` (SMTP and fake), email worker, token issue, retry and cleanup, Mailpit in Compose | Email with PDF and confirm link appears in Mailpit, retry works |
| 12 | 6 | frontend | Quotation submission and progress (polling), history and detail pages | Customer sees progress and the finished quotation |
| 13 | 7 Orders | backend | Confirmation preview and POST, atomic reservation, order endpoints, expiry sweep | Concurrency tests C1 to C13 pass |
| 14 | 7 | frontend | Confirmation page (preview then confirm), order history | End-to-end flow works in the Compose stack |
| 15 | 7 | backend, frontend | Admin: materials, prices, inventory, rates, quotation review, job monitor | Admin can maintain master data, with audit entries |
| 16 | 8 Hardening | all | Security review, monitoring, backups with restore test, cross-repo smoke test in CI | Production-readiness review passed |
| 17 | 0 Spike (parallel, later) | cad-worker | Inventor proof of concept per the [checklist](phase3/03-cad-and-email-contracts.md). **Replaced by [ADR-004](adr/0004-prebuilt-3d-catalog.md)** | Repeatable PDF from a real template, then the real worker passes the same contract tests |

## 4. Traceability: source plan requirements to documents

| Source plan section | Covered in |
|---|---|
| §1 Executive summary, no reservation at quotation | [Requirements](phase2/01-requirements-and-pricing.md), [confirmation](phase2/03-confirmation-and-reservation.md) |
| §2 Products and customer journey | [API summary](phase3/02-api-summary.md), [workflow](phase3/01-backend-architecture.md) |
| §3 Architecture decisions | [ADR-001](adr/0001-postgresql-only-modular-monolith.md), [ADR-002](adr/0002-email-sender-interface.md) |
| §4 Architecture and environments | [Backend architecture](phase3/01-backend-architecture.md), [Phase 4](phase4/01-repositories-and-operations.md) |
| §5 Phase 1 (1.1 to 1.9) | [Core ERD](phase1/01-erd-core.md), [BOM and DAG](phase1/02-bom-operations-dag.md), [Quotations and jobs](phase1/03-quotations-orders-jobs.md), [`schema.sql`](phase1/schema.sql), [state machines](phase1/04-state-machines.md). Alembic migration and SQLAlchemy models are deferred to the backend repo by agreement |
| §5 Phase 2 (2.1 to 2.7) | [Requirements and pricing](phase2/01-requirements-and-pricing.md), [scheduling](phase2/02-scheduling-engine.md), [confirmation](phase2/03-confirmation-and-reservation.md) |
| §5 Phase 3 (3.1 to 3.10) | [Backend architecture](phase3/01-backend-architecture.md), [API](phase3/02-api-summary.md), [contracts](phase3/03-cad-and-email-contracts.md), [policy](phase3/04-reliability-and-security-policy.md). The FastAPI skeleton is deferred by agreement |
| §5 Phase 4 (4.1 to 4.5) | [Phase 4 doc](phase4/01-repositories-and-operations.md), [`compose/`](../compose/docker-compose.yml), [`env-examples/`](../env-examples/) |
| §6 CAD automation | [CAD contract](phase3/03-cad-and-email-contracts.md), spike checklist |
| §7 Pricing and sourcing | [Pricing](phase2/01-requirements-and-pricing.md), provider integrations deferred (noted in [Phase 1a](phase1/01-erd-core.md)) |
| §8 Frontend and UX | Repo outline and design guidelines in [Phase 4](phase4/01-repositories-and-operations.md), pages in the [API summary](phase3/02-api-summary.md). A detailed UI design is **not** part of this package |
| §9 Testing strategy | Test case tables in [requirements](phase2/01-requirements-and-pricing.md), [scheduling](phase2/02-scheduling-engine.md), [confirmation](phase2/03-confirmation-and-reservation.md), [BOM and DAG](phase1/02-bom-operations-dag.md), CAD and email contract examples, CI outline |
| §10 Roadmap | Section 3 above |
| §11 Open business rules | [Assumptions register](00-assumptions.md) |
| §12 Instructions for the implementation agent | Constraints honored: placeholders only, no invented formulas, PostgreSQL only, snapshots, no reservation at quotation time, no permanent PDFs |

Gaps (deliberate): SQLAlchemy models, Alembic migration, FastAPI skeleton, detailed UI design, real Inventor integration.

## 5. Approval checklist for the owner

- [ ] Confirm or change each default in the [assumptions register](00-assumptions.md) (A-01 to A-11) and the design assumptions D-01 to D-10.
- [ ] Choose the GitHub organization name and the email provider (A-09).
- [ ] Decide the open points in section 1 (customer-visible price lines, expiry basis, CAD transport option, order cancellation).
- [ ] Provide real product parameters, BOMs, materials, durations, rates and transport data when available. Until then all data is placeholder.
- [ ] Approve the pricing structure, or supply the business's own costing method (A-03).
- [ ] Approve the backlog order in section 3.
