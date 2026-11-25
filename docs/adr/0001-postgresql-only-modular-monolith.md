# ADR-001: PostgreSQL only, modular monolith

- **Status:** Accepted
- **Date:** 2026-11-25
- **Deciders:** Project owner

## Context

The platform has one core workflow (configure, quote, plan, generate PDF, email, confirm, reserve). All modules share the same data and transactions. The only component with a different runtime is the CAD worker, which needs Windows and Autodesk Inventor.

## Decision

- PostgreSQL is the only datastore. It also provides the job queue (`jobs` table, claimed with `FOR UPDATE SKIP LOCKED`). No Redis, RabbitMQ, Kafka or second database.
- The backend is one deployable FastAPI application with strict module boundaries.
- The CAD worker is a separate Windows application that talks to the backend through the job contract.
- Background workers (quotation, email, cleanup) run from the backend codebase as separate processes.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Microservices per module | Independent deploys | Distributed transactions for reservation and quotation, much more operations work |
| Redis or RabbitMQ queue | Higher throughput | Second system to run. The `jobs` table already gives atomic claim, retry and audit in the same transaction as business data |
| Run Inventor inside the web app | Fewer moving parts | Inventor automation is slow, stateful and Windows-only. It must not block HTTP requests |

## Consequences

- Quotation and job creation, and order and reservation creation, are single ACID transactions.
- Queue throughput is limited by PostgreSQL, which is sufficient for a four-product quotation workload.
- Module boundaries must be enforced by convention and review (see [backend architecture](../phase3/01-backend-architecture.md)).
