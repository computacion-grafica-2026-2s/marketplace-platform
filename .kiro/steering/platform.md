---
inclusion: always
---

# marketplace-platform rules

This repository holds architecture documents, ADRs, local Docker Compose, env examples and integration scripts for the parametric marketplace. It contains no application code. The source specification is `parametric_marketplace_architecture_plan.md`.

## Rules
- Documents are the source of design truth. When implementation shows a document is wrong, update the document and record a decision in `docs/adr/` or `docs/00-assumptions.md` instead of leaving them inconsistent.
- All data in the docs is PLACEHOLDER data unless the business owner supplied it. Never invent prices, rates, formulas, lead times, product parameters or drawing rules.
- The four repositories live in the GitHub organization `computacion-grafica-2026-2s` as siblings: marketplace-platform, marketplace-backend, marketplace-frontend, marketplace-cad-worker. Never create repositories under a personal account. Do not use submodules.
- The backend repository owns the database schema and the contract schemas. `docs/phase1/schema.sql` and `docs/phase3/cad-contract/` are the design baseline and must be kept in sync with the backend after it adopts them.
- Secrets never go into the repository. Only `*.example` env files are committed. `.env` files stay ignored.
- Validate what you change: `docker compose config` for Compose, apply `schema.sql` to a throwaway PostgreSQL for schema changes, validate contract examples against the JSON Schemas, check relative links.
- Work on a branch and open a pull request. Do not push directly to `main`.
