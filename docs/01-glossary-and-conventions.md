# Glossary and Documentation Conventions

## Glossary

| Term | Meaning |
|---|---|
| **Quotation** | An offer and planning estimate for one configured product. It does **not** reserve stock and does not authorize manufacturing |
| **Order** | Created only after the customer confirms an unexpired quotation and all required stock is reserved in one transaction |
| **Reservation** | A row in `inventory_reservations` holding a quantity of a material for one order. Created only at confirmation |
| **Snapshot** | Immutable copy of the data used for a calculation (configuration, prices, stock assumptions, durations, rules), stored on the quotation. Later admin changes never alter it |
| **Configuration** | Customer-chosen parameter values for a product, validated and normalized by the backend |
| **BOM** | Bill of materials: the components and materials a product requires |
| **Component** | A reusable sub-product (for example a chair) that is part of a sellable product |
| **Operation** | A unit of work (fabrication, assembly, packaging, transportation) in the production DAG. Procurement tasks are generated per quotation |
| **DAG** | Directed acyclic graph of operations and dependencies |
| **CPM** | Critical Path Method: earliest start and finish computed over the DAG |
| **ES / EF** | Earliest start / earliest finish of an operation, in working days |
| **Job** | A row in the PostgreSQL `jobs` table claimed by a worker (calculation, CAD, email, cleanup) |
| **Outbox pattern** | Writing the business row and its job in the same transaction so neither exists without the other |
| **Idempotent** | Running the same request or job twice has the same effect as once |
| **Mock CAD worker** | A stand-in worker implementing the CAD job contract and producing a placeholder PDF |

## Conventions

- **Language and format:** Markdown, GitHub-flavored. Diagrams use Mermaid in fenced blocks. SQL is PostgreSQL 14 or newer.
- **Naming:** tables `snake_case` plural. Columns `snake_case`. Status values `UPPER_SNAKE_CASE`. Job types `UPPER_SNAKE_CASE`. API paths `kebab-case` under `/api/v1`.
- **Identifiers:** UUID primary keys (`gen_random_uuid()`). Business codes (`products.code`, `materials.code`) are human-readable and unique.
- **Money and quantities:** `NUMERIC`, never floating point. Currency amounts `NUMERIC(18,2)` for totals, `NUMERIC(18,4)` for unit prices. Quantities `NUMERIC(18,4)`.
- **Time:** `TIMESTAMPTZ` stored in UTC. Calendar dates (`estimated_delivery_date`) are `DATE`.
- **Placeholder data:** Any illustrative value is labeled `PLACEHOLDER`. Do not treat it as real.
- **Assumptions:** Anything decided without business input gets an ID in [00-assumptions.md](00-assumptions.md) and is referenced as `(A-xx)` or `(D-xx)`.
- **Cross references:** Use relative links. Each document ends with its open assumptions where relevant.
- **ADRs:** One file per decision under `docs/adr/`, numbered `NNNN-title.md`, using the [template](adr/0000-template.md).
