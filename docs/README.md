# marketplace-platform: Design Documentation

This repository (`marketplace-platform`) holds the architecture and design package for the parametric product quotation platform. The source specification is [`../parametric_marketplace_architecture_plan.md`](../parametric_marketplace_architecture_plan.md). The documents below implement its four design phases. They contain no feature code.

> **Status:** Draft for review. All product data (parameters, BOMs, materials, durations, prices) is **illustrative placeholder data**, not real business data. Every business-controlled value is tracked in [`00-assumptions.md`](00-assumptions.md).

## Document map

| # | Document | Phase / Task |
|---|---|---|
| 00 | [Assumptions register](00-assumptions.md) | Task 1 |
| 01 | [Glossary and conventions](01-glossary-and-conventions.md) | Task 1 |
| ADR | [Decision records](adr/) ([template](adr/0000-template.md), [ADR-001](adr/0001-postgresql-only-modular-monolith.md), [ADR-002](adr/0002-email-sender-interface.md), [ADR-003](adr/0003-resend-http-api-in-production.md)) | Task 1, 11 |
| P1a | [Core ERD: identity, catalog, materials](phase1/01-erd-core.md) | Task 2 |
| P1b | [BOM, operations and DAG model](phase1/02-bom-operations-dag.md) | Task 3 |
| P1c | [Quotations, orders, jobs: ERD and dictionary](phase1/03-quotations-orders-jobs.md) | Task 4 |
| P1c | [`schema.sql` (full PostgreSQL DDL draft)](phase1/schema.sql) | Task 4 |
| P1d | [State machines](phase1/04-state-machines.md) | Task 5 |
| P2a | [Requirements, aggregation and pricing](phase2/01-requirements-and-pricing.md) | Task 6 |
| P2b | [Scheduling engine](phase2/02-scheduling-engine.md) | Task 7 |
| P2c | [Confirmation and atomic reservation](phase2/03-confirmation-and-reservation.md) | Task 8 |
| P3a | [Backend architecture and workflow](phase3/01-backend-architecture.md) | Task 9 |
| P3b | [API summary](phase3/02-api-summary.md) and [`openapi-draft.yaml`](phase3/openapi-draft.yaml) | Task 10 |
| P3c | [CAD, mock worker and email contracts](phase3/03-cad-and-email-contracts.md), [JSON Schemas](phase3/cad-contract/) | Task 11 |
| P3d | [Error, retry, idempotency and security policy](phase3/04-reliability-and-security-policy.md) | Task 12 |
| P4 | [Repositories and operations](phase4/01-repositories-and-operations.md), [`compose/`](../compose/), [env examples](../env-examples/) | Task 13 |
| 99 | [Consistency review, risks, roadmap](99-review-risks-roadmap.md) | Task 14 |
| AP | [Agent prompts and steering files for implementation](agent-prompts/README.md) | Handoff |

## Reading order

1. Assumptions and glossary (00, 01).
2. Phase 1 (data model), then Phase 2 (planning rules, which depend on the model).
3. Phase 3 (API and contracts), then Phase 4 (repos and operations).
4. The review document (99) for the traceability matrix, risk register and implementation backlog.

## Fixed decisions (from the source plan)

PostgreSQL is the only datastore (including the job queue). Backend is a FastAPI modular monolith. Inventory is reserved **only** on order confirmation. Quotations hold immutable snapshots. PDFs are never stored permanently. Status updates use REST polling. There is no shopping cart or payment flow.
