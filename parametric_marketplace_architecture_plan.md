# Parametric Product Marketplace --- Architecture & Implementation Plan

**Project type:** Parametric product configuration, quotation,
production planning, and CAD-document delivery platform\
**Database:** PostgreSQL only\
**Backend:** Python / FastAPI\
**Frontend:** Next.js / TypeScript\
**CAD integration:** Autodesk Inventor through a dedicated Windows
worker\
**Architecture:** Modular monolith with asynchronous background
processing\
**Document status:** Consolidated planning specification

------------------------------------------------------------------------

## 1. Executive summary

The platform allows customers to register, sign in, browse four
predefined products, configure product parameters, and request a
quotation. The system calculates an administrator-controlled price and
estimates procurement, fabrication, final assembly, packaging, and
transportation time.

After the quotation is calculated, a Windows-based CAD worker updates
the corresponding parametrized Autodesk Inventor model and exports a PDF
containing the technical plans. The system emails the customer the
quotation details, expiration date, and PDF. The email also contains an
action that allows the customer to confirm the order.

**Inventory is not reserved when a quotation is requested.** Material
reservation occurs only after the customer confirms the order through
the secure confirmation action in the email. Confirmation must be
validated against the quotation's status and expiration date, and the
reservation must be atomic.

This is not a conventional e-commerce marketplace. There is no shopping
cart or payment checkout in the initial scope.

## 2. Products and customer journey

The platform initially supports exactly four products:

1.  Interior study furniture.
2.  Exterior study furniture.
3.  Music boxes.
4.  Drone chassis.

Each product has an existing parametrized Autodesk Inventor model.
Product parameters, constraints, and mappings to Inventor parameter
names should be defined explicitly rather than hardcoded independently
in the frontend and backend.

### Customer journey

1.  Customer registers and logs in.
2.  Customer views the product dashboard.
3.  Customer selects one of the four products.
4.  Customer modifies the available parameters.
5.  Customer submits a quotation request.
6.  Backend validates and normalizes the configuration.
7.  Backend calculates material requirements, price, and
    production/delivery schedule.
8.  CAD worker updates the corresponding Inventor model and generates
    the PDF.
9.  System sends an email containing:
    -   Product and configuration summary.
    -   Price and cost breakdown as appropriate.
    -   Procurement, fabrication, assembly, packaging, and
        transportation estimates.
    -   Total estimated delivery time/date.
    -   Quotation expiration date.
    -   PDF technical plans.
    -   Secure **Confirm order** action.
10. Customer can confirm the order before expiration.
11. On successful confirmation, the system reserves the required
    inventory and creates/activates the order.
12. Customer can consult quotation and order history in their account.

### Important distinction

A quotation is an offer and planning estimate. It does not reserve stock
and does not authorize manufacturing. An order is created/confirmed only
after the customer performs the confirmation action and the system
successfully reserves the required inventory.

## 3. Architecture decisions

  -----------------------------------------------------------------------
  Concern                             Decision
  ----------------------------------- -----------------------------------
  Database                            PostgreSQL only

  Backend                             Python with FastAPI

  Frontend                            Next.js with TypeScript

  ORM                                 SQLAlchemy 2

  Database migrations                 Alembic

  Validation/settings                 Pydantic and Pydantic Settings

  Architecture                        Modular monolith

  CAD execution                       Separate Windows worker

  Inventor integration                Autodesk Inventor API / iLogic;
                                      validate with proof of concept

  Background jobs                     PostgreSQL-backed job queue

  Pricing                             Administrator-maintained prices and
                                      rules

  Production procedures               Predefined initially

  Material providers                  Manual/administrator-maintained
                                      initially; integrations deferred

  PDF persistence                     No permanent PDF/document table in
                                      initial scope

  PDF lifecycle                       Temporary file, email attachment,
                                      cleanup after successful submission
                                      or retention timeout

  Email                               Automatically sent after quotation
                                      and PDF generation succeed

  Inventory reservation               Only after customer confirms the
                                      order

  Quotation expiration                Required

  Customer status updates             REST polling initially

  Shopping cart                       Not required
  -----------------------------------------------------------------------

### Why a modular monolith?

The business modules share one PostgreSQL database and one core
workflow. They do not need to be deployed as independent microservices.
Clear module boundaries provide maintainability without unnecessary
distributed-system complexity.

The CAD worker is separate because it has a distinct Windows/Inventor
runtime requirement. The web application must never automate Inventor
directly in an HTTP request.

## 4. High-level architecture

``` mermaid
flowchart TB
    Customer[Customer / Administrator]

    subgraph Frontend["Frontend repository"]
        UI[Next.js application]
    end

    subgraph Backend["Backend repository — Python"]
        API[FastAPI]
        Auth[Authentication and authorization]
        Catalog[Product catalog and configuration]
        Materials[Materials and administrator pricing]
        Planning[Production planning and scheduling]
        Quotation[Quotation engine]
        Orders[Order confirmation and inventory reservation]
        Jobs[Job coordinator]
        Email[Email notifications]
    end

    subgraph DB["PostgreSQL — only database"]
        Database[(PostgreSQL)]
        Queue[Background jobs]
        Inventory[Inventory and reservations]
    end

    subgraph CAD["CAD worker repository — Windows"]
        Worker[CAD worker]
        Inventor[Autodesk Inventor API / iLogic]
        PDF[Temporary PDF output]
    end

    MailProvider[Email provider]

    Customer <--> UI
    UI <--> API
    API --> Auth
    API --> Catalog
    Catalog --> Materials
    Materials --> Planning
    Planning --> Quotation
    Quotation --> Database
    Jobs <--> Queue
    Database <--> Inventory
    Queue <--> Worker
    Worker --> Inventor
    Inventor --> PDF
    PDF --> Email
    Email --> MailProvider
    Orders --> Inventory
    Email --> Database
```

### Main deployment environments

**Application environment (Linux or compatible hosting):** - Next.js
frontend. - FastAPI backend. - PostgreSQL. - Backend job workers
(quotation coordination and email delivery). - Temporary file area if
required.

**CAD environment (Windows):** - Autodesk Inventor installed and
appropriately licensed. - CAD worker. - Inventor templates and drawing
templates. - Temporary PDF output directory.

The Windows worker connects to PostgreSQL through a private network or
VPN where possible. PostgreSQL must not be exposed directly to the
public internet. The worker should claim only jobs intended for its
worker type.

## 5. The four design phases --- primary planning work

The following four phases are the required design deliverables. They
should be completed and reviewed before asking an implementation agent
to build the entire system.

### Phase 1 --- Complete PostgreSQL ERD and data model

**Objective:** Define the authoritative data model, relationships,
constraints, indexes, and lifecycle records.

The backend repository owns the database schema. Other repositories
consume API contracts and job payloads; they must not maintain competing
copies of database models.

#### 1.1 Identity and access

**users** - `id` UUID primary key - `name` - `email` unique -
`password_hash` - `role` (`CUSTOMER`, `ADMIN`) - `is_active` -
`created_at` - `updated_at`

Use secure password hashing, authorization checks, and protected
customer resources. Customers may access only their own quotations and
orders. Administrators can manage catalog, prices, materials,
procedures, and operational records.

#### 1.2 Product catalog and configuration

**products** - `id` UUID primary key - `name` - `description` -
`category` - `image_reference` - `inventor_template_reference` -
`is_active` - timestamps

**product_parameters** - `id` - `product_id` foreign key - `name` -
`display_name` - `inventor_parameter_name` - `data_type` -
`default_value` (JSONB where appropriate) - `min_value` / `max_value`
where applicable - `unit` - `options` (JSONB where appropriate) -
`is_required` - `display_order`

Parameter definitions should support numeric dimensions, dropdown
options, booleans, and other explicitly supported types. Validate values
on the backend even if the frontend also validates them.

#### 1.3 Materials, stock, and prices

**materials** - `id` - `name` - `description` - `unit` - `unit_price` or
a separately modeled price record - `available_quantity` -
`procurement_lead_time_days` - `is_active` - `updated_at`

Administrators maintain material prices, available stock, and
procurement estimates initially.

For stronger auditability, consider a separate **material_prices** table
with effective dates and an administrator/change audit trail rather than
overwriting prices without history.

**providers** and **material_providers** are optional initial-scope
extensions. The initial implementation can use administrator-maintained
estimates without live provider integration. Future provider records can
include provider, material, quoted price, lead time, preferred status,
and last update.

#### 1.4 Product composition and bill of materials

Products may be assemblies composed of components, and components may be
reused.

Suggested entities:

**product_components** - `id` - `parent_product_id` -
`component_product_id` (nullable if the component is a non-catalog
internal component) - `name` - `quantity` - `is_active`

**product_materials** or **operation_materials** - `id` -
product/component/operation reference as appropriate - `material_id` -
quantity or quantity formula - unit

The design must distinguish a reusable product component from a material
consumed by a production operation. Avoid duplicating BOM requirements
across multiple tables without a clear ownership rule.

#### 1.5 Predefined production procedures

Production procedures are predefined in the initial release;
administrators do not need a procedure editor in the first version.

**production_operations** - `id` - `product_id` or `component_id` -
`name` - `operation_type` (`PROCUREMENT`, `FABRICATION`, `ASSEMBLY`,
`PACKAGING`, `TRANSPORTATION`) - `duration` and unit - `sequence` for
presentation only - optional configuration conditions - `is_active`

**operation_dependencies** - `id` - `predecessor_operation_id` -
`successor_operation_id`

**operation_materials** - `id` - `operation_id` - `material_id` -
required quantity or formula - unit

The dependency model must support a directed acyclic graph (DAG).
Validate that procedures contain no cycles. Do not rely on a simple
sequence number to represent parallel operations.

#### 1.6 Quotations and snapshots

**quotations** - `id` UUID primary key - `user_id` foreign key -
`product_id` foreign key - `status` - `configuration` JSONB -
`material_requirements_snapshot` JSONB, or normalized quotation material
rows - `production_schedule_snapshot` JSONB - `pricing_snapshot` JSONB -
`procurement_duration` - `fabrication_duration` - `assembly_duration` -
`packaging_duration` - `transportation_duration` -
`estimated_total_duration` - `estimated_delivery_date` - `total_price` -
`currency` - `expires_at` - `created_at` - `completed_at`

**quotation_materials** - `id` - `quotation_id` - `material_id` -
provider reference if applicable - required quantity - allocated/planned
stock quantity - missing quantity - unit price snapshot - subtotal

Quotation records must preserve the exact configuration, material
prices, inventory assumptions, operation durations, and calculation
rules used at quotation time. Later changes to administrator-maintained
data must not alter historical quotations.

No permanent `quotation_documents` table is required in the initial
scope because PDFs are generated temporarily and emailed.

#### 1.7 Orders and inventory reservations

**orders** - `id` UUID primary key - `quotation_id` unique foreign key -
`user_id` foreign key - `status` - `confirmed_at` - timestamps

**inventory_reservations** - `id` - `order_id` - `material_id` -
`quantity` - `status` (`ACTIVE`, `RELEASED`, `CONSUMED`, `EXPIRED` where
applicable) - `reserved_at` - `released_at`

A reservation is created only after successful order confirmation.
Reservation rows must be created atomically with stock
updates/allocations so concurrent confirmations cannot reserve the same
inventory.

For an initial single-location inventory model, a quantity field on
`materials` may be enough. If multiple warehouses or stock locations
become relevant, introduce `inventory_locations` and location-specific
stock records.

#### 1.8 Jobs and email audit

**jobs** - `id` - `quotation_id` or `order_id` reference as
appropriate - `job_type` - `status` - `payload` JSONB - `attempts` -
`max_attempts` - `available_at` - `locked_at` - `locked_by` -
`last_error` - `completed_at` - `created_at`

**email_logs** - `id` - `quotation_id` / `order_id` as appropriate -
recipient - message type - status - provider message identifier -
sent/accepted timestamp - error details

Email logs are useful for diagnosing delivery failures and retries. A
provider accepting an email is not proof that the recipient read it or
that it reached the inbox.

#### 1.9 Database design requirements

-   Use UUID primary keys consistently.
-   Use foreign keys and appropriate delete/update behavior.
-   Use `NUMERIC`/`DECIMAL` for money and quantities where precision
    matters; do not use floating-point types for currency.
-   Store timestamps with timezone awareness (`TIMESTAMPTZ`).
-   Add indexes for foreign keys, status, expiration, job availability,
    and common user-history queries.
-   Use database constraints for nonnegative stock/quantities and valid
    statuses where appropriate.
-   Use JSONB for flexible configuration and immutable calculation
    snapshots, not as a replacement for all relational structure.
-   Define transaction boundaries for quotation creation, job creation,
    order confirmation, and reservations.
-   Use Alembic migrations.
-   Include seed data for the four products and their initial predefined
    procedures.

**Phase 1 deliverables:** 1. ER diagram. 2. Data dictionary. 3.
SQLAlchemy model definitions. 4. Constraints and index plan. 5. Alembic
initial migration. 6. Seed-data strategy. 7. Documented state
transitions for quotations, orders, reservations, and jobs.

### Phase 2 --- Production planning engine specification

**Objective:** Define how material requirements, stock availability,
procurement, parallel fabrication, assembly, packaging, and
transportation produce a defensible delivery estimate.

This is a core domain capability and should be specified before
finalizing all implementation details.

#### 2.1 Material requirements

For a configured product: 1. Resolve its components and BOM. 2. Evaluate
any quantity formulas using validated parameters. 3. Aggregate demand
for each material across the complete product. 4. Compare total demand
against available stock. 5. Determine available quantity and missing
quantity. 6. Record the inventory assumptions in the quotation snapshot.

For material (m):

\[ Q\_{`\text{missing}`{=tex},m} = `\max`{=tex}(0,
Q\_{`\text{required}`{=tex},m} - Q\_{`\text{available}`{=tex},m}) \]

Do not let separate components independently count the same stock.
Aggregate demand at the quotation level before planning procurement.

**Quotation-stage stock is informational only.** Do not decrement stock
or create active reservations when generating a quotation.

#### 2.2 Procurement estimates

For the initial version: - Administrators maintain available
quantities. - Administrators maintain estimated procurement lead
times. - Provider selection is not automated. - No Amazon or
supplier-site integration is required. - Missing material quantities
produce procurement tasks in the plan.

A later sprint may add provider discovery or API integrations. Such
integrations should be isolated behind a provider/sourcing interface and
must not be required by the initial quotation engine.

#### 2.3 Production dependency graph

Represent procedures as a directed acyclic graph (DAG). Operations can
run in parallel when their dependencies and resources allow.

Example: interior study furniture made of a table and chair.

-   Table materials are available.
-   Table fabrication takes 5 days.
-   Chair materials are unavailable and take 2 days to procure.
-   Chair fabrication takes 3 days.
-   Final assembly takes 1 day.

The schedule is:

``` text
Day 0 ───────────────────────────────── Day 5
Table fabrication: 5 days

Day 0 ── Day 2 ─────────────────────── Day 5
Chair procurement: 2 days
             Chair fabrication: 3 days

Day 5 ── Day 6
Final assembly: 1 day
```

The components are ready after:

\[ T\_{`\text{components}`{=tex}} = `\max`{=tex}(5, 2+3)=5 \]

With one day of final assembly:

\[ T\_{`\text{manufacturing}`{=tex}} = 5+1=6
`\text{ working days}`{=tex} \]

Do not add all activity durations blindly. Independent activities
overlap.

#### 2.4 Scheduling algorithm

Use a topological ordering of the DAG and earliest-start/earliest-finish
calculations (Critical Path Method for the initial
unconstrained-resource model).

For each operation (i):

\[ ES_i = `\max`{=tex}(EF_j), `\quad `{=tex}j `\in `{=tex}Pred(i) \]

\[ EF_i = ES_i + D_i \]

For operations without predecessors, (ES_i=0).

The project completion time is the finish time of the terminal
operation(s), taking dependencies into account.

Initial assumptions: - Independent operations can run in parallel. -
Manufacturing capacity is effectively available. - Procurement tasks can
overlap where independent. - Each operation has a deterministic
estimated duration. - Final assembly waits for all required
components. - Use working-day calendars once operating days and holidays
are defined.

Document these assumptions in the quotation. Later versions may add
machine capacity, workforce constraints, shift calendars, batch sizes,
and resource-constrained scheduling.

#### 2.5 Delivery estimate stages

The plan must explicitly account for all five stages:

1.  **Procurement:** Time to obtain missing materials.
2.  **Fabrication:** Component manufacturing operations.
3.  **Final assembly:** Activities that require components to be ready.
4.  **Packaging:** Preparation of the completed product for shipment.
5.  **Transportation:** Estimated transit to the customer's address.

These stages should be represented as operations and dependencies, not
simply added as independent duration fields. For example, procurement
can overlap with fabrication of components whose materials are already
available.

Transportation should be estimated using an administrator-maintained
approximation initially. Capture the destination information needed for
a useful estimate, while avoiding claims of precise carrier scheduling
before an integration exists.

The scheduler should calculate the total elapsed time from the
dependency graph, including packaging and transportation. The email
should present a breakdown by stage and a total estimated delivery date
or range.

#### 2.6 Scheduling edge cases

Specify behavior for: - No material stock. - Partial stock. - Multiple
operations requiring the same material. - Components with shared
materials. - Multiple independent procurement tasks. - Missing or
invalid operation dependencies. - Cyclic procedure definitions. -
Zero-duration operations. - Material lead times that are unknown. -
Expired quotations whose assumptions are no longer current.

Do not silently assume unknown procurement or transport times are zero.
Return an explicit "estimate unavailable" or administrator-configured
fallback state.

#### 2.7 Inventory confirmation and reservation

When the customer confirms an unexpired quotation: 1. Validate the
confirmation token and quotation ownership. 2. Check quotation status
and expiration. 3. Recheck current stock in a transaction. 4. Attempt to
reserve all required material quantities atomically. 5. If stock is
insufficient, do not partially confirm the order. Mark the confirmation
for review or require a refreshed quotation. 6. Create the order and its
reservation rows in the same transaction. 7. Mark the quotation as
accepted/converted. 8. Schedule subsequent order-processing work.

Use row-level locking or another safe concurrency strategy to prevent
two orders from reserving the same stock. Confirmation endpoints must be
idempotent: repeated clicks must not create duplicate orders or
reservations.

**Phase 2 deliverables:** 1. BOM and component composition rules. 2.
Production-operation and dependency model. 3. Material
aggregation/allocation algorithm. 4. DAG validation and scheduling
algorithm. 5. Working-day and transportation assumptions. 6. Example
schedules and automated test cases. 7. Atomic reservation and
confirmation specification.

### Phase 3 --- Backend architecture and API contracts

**Objective:** Define module boundaries, service responsibilities, API
endpoints, job contracts, error handling, and security.

#### 3.1 Recommended Python stack

  -----------------------------------------------------------------------
  Concern                             Technology
  ----------------------------------- -----------------------------------
  Language                            Python

  REST API                            FastAPI

  ORM                                 SQLAlchemy 2

  Migrations                          Alembic

  Validation                          Pydantic

  Settings                            Pydantic Settings

  PostgreSQL driver                   psycopg

  Testing                             pytest

  HTTP client                         httpx

  Scheduling/graph algorithms         Python domain code; NetworkX only
                                      if it materially helps

  CAD worker                          Python/COM proof of concept or
                                      C#/.NET
  -----------------------------------------------------------------------

Use FastAPI's generated OpenAPI specification as the contract consumed
by the frontend. Keep request/response schemas separate from persistence
models.

#### 3.2 Backend modules

``` text
backend/
├── app/
│   ├── main.py
│   ├── core/
│   │   ├── config.py
│   │   ├── security.py
│   │   ├── database.py
│   │   └── exceptions.py
│   ├── modules/
│   │   ├── authentication/
│   │   ├── users/
│   │   ├── products/
│   │   ├── configuration/
│   │   ├── materials/
│   │   ├── production/
│   │   ├── quotations/
│   │   ├── orders/
│   │   ├── inventory/
│   │   ├── cad/
│   │   └── notifications/
│   ├── infrastructure/
│   │   ├── persistence/
│   │   ├── job_queue/
│   │   ├── email/
│   │   └── inventor/
│   └── workers/
│       ├── quotation_worker.py
│       ├── cad_worker.py
│       └── email_worker.py
├── migrations/
├── tests/
├── scripts/
├── .env.example
├── .gitignore
├── pyproject.toml
└── README.md
```

The `cad_worker.py` in the backend can represent job coordination or a
shared worker contract. Actual Inventor execution belongs in a
separately deployable Windows application/repository.

#### 3.3 Module responsibilities

-   **Authentication:** registration, login, password recovery, roles,
    sessions/tokens.
-   **Products:** catalog, product status, parameter definitions,
    Inventor template references.
-   **Configuration:** normalize and validate customer input; map
    frontend parameters to Inventor names.
-   **Materials:** material catalog, administrator-maintained prices,
    quantities, lead times.
-   **Production:** BOM resolution, procedure graph, procurement
    planning, schedule calculations.
-   **Quotations:** price calculation, snapshots, expiration, quotation
    lifecycle.
-   **Inventory/orders:** customer confirmation, stock revalidation,
    atomic reservations, order lifecycle.
-   **CAD coordination:** enqueue CAD generation, track result, handle
    failures.
-   **Notifications:** email templates, send attempts, provider
    response, retry handling.

#### 3.4 Pricing model

Administrators determine and maintain prices. The quotation engine
calculates the result using the current approved price data and product
configuration.

A general model is:

\[ C\_{`\text{total}`{=tex}} = C\_{`\text{materials}`{=tex}} +
C\_{`\text{assembly}`{=tex}} + C\_{`\text{manufacturing}`{=tex}} +
C\_{`\text{additional}`{=tex}} \]

For materials:

\[ C\_{`\text{materials}`{=tex}} = `\sum`{=tex}\_{m=1}\^{n} Q_m P_m \]

The exact formulas, labor rates, overhead, margins, taxes, and rounding
rules must be specified by administrators/business owners. Do not invent
them in code.

Persist a price snapshot in each quotation so later price changes do not
alter existing quotations.

#### 3.5 Suggested API surface

Authentication: - `POST /api/v1/auth/register` -
`POST /api/v1/auth/login` - `POST /api/v1/auth/refresh` if using refresh
tokens - `POST /api/v1/auth/logout`

Products/configuration: - `GET /api/v1/products` -
`GET /api/v1/products/{product_id}` -
`GET /api/v1/products/{product_id}/parameters` -
`POST /api/v1/products/{product_id}/validate-configuration`

Quotations: - `POST /api/v1/quotations` - `GET /api/v1/quotations` -
`GET /api/v1/quotations/{quotation_id}` -
`GET /api/v1/quotations/{quotation_id}/status`

Order confirmation: - `GET /api/v1/confirmations/{token}` for a safe
confirmation page/preview - `POST /api/v1/confirmations/{token}` to
perform confirmation

The confirmation token must be high entropy, securely stored (preferably
as a hash), scoped to one quotation, expiring, and
single-use/idempotent. Avoid performing a stock-changing action merely
because an email security scanner follows a link. A GET should display a
confirmation page; the customer should explicitly confirm with a POST
action.

Administration: - `POST/PATCH /api/v1/admin/products/...` -
`POST/PATCH /api/v1/admin/materials/...` -
`POST/PATCH /api/v1/admin/prices/...` -
`POST/PATCH /api/v1/admin/inventory/...`

Exact endpoint payloads should be designed after the ERD and domain
model are approved.

#### 3.6 Background processing with PostgreSQL

PostgreSQL can coordinate jobs using a `jobs` table and atomic claims
with `FOR UPDATE SKIP LOCKED`. No Redis, RabbitMQ, Kafka, or second
database is required initially.

A worker claim should: - Select an eligible pending job. - Lock it
without blocking other workers from claiming different jobs. - Mark it
as processing and record worker identity/lock time. - Commit the
claim. - Execute outside the database transaction. - Record success or
failure in a new transaction.

Implement: - Retry limits and backoff. - Recovery of jobs stuck after
worker crashes. - Idempotent handlers. - Job type and worker capability
routing. - Error details and operational logs.

A transactional outbox or atomic quotation-plus-job creation pattern
should prevent a quotation from being committed without its required
processing job.

#### 3.7 Quotation processing workflow

``` mermaid
flowchart TD
    A[Customer submits configuration]
    A --> B[Validate configuration]
    B --> C[Create quotation and snapshot]
    C --> D[Resolve BOM and material demand]
    D --> E[Calculate price and production schedule]
    E --> F{Calculations valid?}
    F -->|No| X[Mark failed / require review]
    F -->|Yes| G[Enqueue CAD job]
    G --> H[Windows worker claims job]
    H --> I[Update Inventor model]
    I --> J[Recalculate and export PDF]
    J --> K[Return temporary PDF result]
    K --> L[Email quotation and PDF]
    L --> M{Email accepted?}
    M -->|No| N[Retry email; retain temporary PDF]
    N --> L
    M -->|Yes| O[Mark quotation SENT]
    O --> P[Delete temporary PDF after successful submission]
    P --> Q[Wait for customer confirmation]
    Q --> R{Unexpired and stock available?}
    R -->|Yes| S[Atomically reserve inventory and create order]
    R -->|No| T[Reject or require refreshed quotation]
```

Price calculation and production scheduling can execute independently
after configuration validation and material requirement resolution. CAD
generation starts only when the quotation data needed for the email is
complete.

#### 3.8 Quotation expiration and status

Suggested quotation statuses: - `PENDING` - `CALCULATING` -
`GENERATING_CAD` - `GENERATING_PDF` - `SENDING_EMAIL` - `SENT` -
`ACCEPTED` - `EXPIRED` - `FAILED` - `REQUIRES_REVIEW`

Suggested order statuses should be separate from quotation statuses, for
example: - `CONFIRMED` - `RESERVATION_FAILED` - `IN_PRODUCTION` -
`COMPLETED` - `CANCELLED`

The business owner must define quotation validity duration. Store
`expires_at` in PostgreSQL and enforce it server-side. A
scheduled/background process may mark quotations expired, but every
confirmation must independently check expiration to avoid relying on a
periodic job.

#### 3.9 Email and temporary PDF lifecycle

-   Generate the PDF from the configured Inventor model.
-   Write it to a unique temporary path.
-   Attach it to the email or use a secure short-lived download link if
    attachment limits require it.
-   If email sending fails, retain the temporary file for bounded
    retries.
-   Delete the file after the provider accepts the email or after a
    configured retention timeout.
-   Do not expose temporary filesystem paths publicly.
-   Keep email delivery logs in PostgreSQL.
-   Do not add a permanent `quotation_documents` table in the initial
    implementation.

#### 3.10 Security and reliability

-   Enforce ownership checks for customer quotation/order resources.
-   Protect administrator routes with role-based authorization.
-   Use secure password hashing.
-   Use HTTPS.
-   Validate all customer configuration server-side.
-   Use parameterized database access through SQLAlchemy.
-   Rate-limit authentication and confirmation endpoints.
-   Make confirmation and job processing idempotent.
-   Use secure, expiring confirmation tokens.
-   Avoid putting secrets or sensitive customer data in job logs.
-   Validate uploaded/address fields and avoid trusting client-supplied
    prices or material requirements.

**Phase 3 deliverables:** 1. Backend module diagram. 2. API endpoint and
schema specification. 3. Job payload and worker contract. 4.
Quotation/order state machines. 5. Error/retry/idempotency policy. 6.
Security and authorization plan. 7. FastAPI project skeleton and OpenAPI
contract.

### Phase 4 --- GitHub organization, repositories, and development operations

**Objective:** Define repository ownership, local development,
integration, environment configuration, and deployment responsibilities.

#### 4.1 GitHub organization

Create one GitHub organization containing sibling repositories:

``` text
organization/
├── marketplace-platform
├── marketplace-frontend
├── marketplace-backend
└── marketplace-cad-worker
```

GitHub organizations contain repositories as siblings; repositories are
not literally nested inside one another.

**marketplace-platform** - Architecture documentation. - ERD and
diagrams. - Architecture decision records. - Docker Compose for local
infrastructure. - Integration scripts. - Deployment documentation. -
Shared development conventions.

**marketplace-frontend** - Next.js and TypeScript application. - Product
dashboard. - Product configurators. - Customer quotation history. -
Confirmation experience. - Admin interface if included in frontend
scope.

**marketplace-backend** - FastAPI application. - SQLAlchemy models and
Alembic migrations. - PostgreSQL access. - Domain/business logic. -
Production scheduler and quotation engine. - Job coordination. -
Authentication and authorization. - Email orchestration and API
contracts.

**marketplace-cad-worker** - Windows worker application. - Inventor
API/iLogic integration. - Product-to-template mapping. - Parameter
updates. - Model recalculation. - Technical drawing/PDF export. -
Temporary output cleanup.

Do not use Git submodules merely to simulate nested repositories.

#### 4.2 Contracts between repositories

-   Backend owns the database schema.
-   Frontend consumes the backend's OpenAPI contract.
-   CAD worker consumes a versioned job payload/contract.
-   Platform repository documents compatible versions and local
    integration setup.
-   Avoid duplicating SQLAlchemy models in frontend or CAD worker.
-   Consider generated TypeScript API types from OpenAPI.

#### 4.3 Local development

Use Docker Compose for local PostgreSQL and the services that can run on
the developer's operating system. The Inventor worker requires a
compatible Windows environment and may not be runnable in the same Linux
container setup.

A developer should be able to: 1. Clone the repositories. 2. Configure
local environment files. 3. Start PostgreSQL. 4. Run migrations and seed
data. 5. Start the backend. 6. Start the frontend. 7. Run tests. 8. Use
a mocked CAD worker in local development when Inventor is unavailable.

Do not make ordinary frontend/backend development depend on a running
Inventor installation.

#### 4.4 Environment variables and `.env`

Use Pydantic Settings for backend configuration. Keep environment
variables validated and typed.

Example backend `.env.example`:

``` env
APP_ENV=development
APP_SECRET_KEY=replace_me
APP_BASE_URL=http://localhost:3000

DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/marketplace

EMAIL_HOST=
EMAIL_PORT=587
EMAIL_USERNAME=
EMAIL_PASSWORD=
EMAIL_FROM=

CAD_WORKER_ENABLED=false
CAD_TEMPLATE_DIRECTORY=
CAD_TEMP_DIRECTORY=

QUOTATION_VALIDITY_DAYS=7
```

Example frontend `.env.example`:

``` env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1
```

Only values intentionally safe for browser exposure may use the
`NEXT_PUBLIC_` prefix. Never place database credentials, email
passwords, application signing keys, or other secrets in
frontend-exposed variables.

Mandatory rules: - `.env` is ignored by Git. - `.env.example` is
committed with placeholders only. - Validate required configuration at
startup. - Use distinct development, test, and production
configuration. - Production secrets should be supplied through
deployment environment variables or a secret manager. - Never hardcode
credentials, hostnames, or machine-specific Inventor paths. - Keep CAD
worker configuration separate from backend API configuration.

#### 4.5 CI/CD and quality

Each repository should have its own CI pipeline: - Frontend: lint,
type-check, unit tests, build. - Backend: formatting/linting, type
checks where adopted, pytest, migration checks. - CAD worker:
Windows-based tests/build and a controlled Inventor integration test
environment. - Platform: validate Compose configuration and
documentation/diagram conventions where practical.

Use pull requests, branch protection, code review, and tagged releases.
Integration tests should verify that the frontend, backend, and worker
contracts remain compatible.

**Phase 4 deliverables:** 1. GitHub organization and repository setup.
2. Repository READMEs and ownership boundaries. 3. Local development
instructions. 4. `.env.example` files and secret-handling policy. 5.
Docker Compose for local PostgreSQL and supported services. 6. CI
workflows. 7. API and worker contract versioning policy. 8. Deployment
and backup documentation.

------------------------------------------------------------------------

## 6. CAD automation and Inventor integration

The CAD integration is a major technical risk and should be validated
early, in parallel with Phase 1.

### Required proof of concept

Using one representative product: 1. Open an existing Inventor template
in a supported Windows environment. 2. Identify and update one or more
named parameters. 3. Recalculate the model. 4. Verify that the resulting
geometry is valid. 5. Update or generate the technical drawing. 6.
Export a PDF. 7. Return a success/failure result to the backend. 8.
Clean up temporary working files safely.

### Technology choice

The business backend remains Python. The CAD worker can be: - Python on
Windows using supported Inventor automation interfaces/COM tooling, if
reliable in the target environment; or - C#/.NET using native Inventor
API integration.

Do not commit to Python COM automation without a proof of concept.
Validate Inventor version compatibility, licensing,
unattended/interactive automation constraints, drawing templates, and
worker recovery behavior.

The worker should use an isolated working copy of each template for each
job. It must not modify the canonical source template.

### Worker job contract

A CAD job should contain or reference: - Job ID. - Quotation ID. -
Product identifier. - Template identifier/version. - Validated parameter
mapping and values. - Output requirements. - Correlation/idempotency
identifier.

The worker should return: - Job ID. - Success/failure. - Error category
and safe diagnostic message. - Temporary PDF location or controlled
transfer reference. - Generation metadata.

Do not trust arbitrary filesystem paths supplied by the public API. The
worker should resolve template identifiers against its own configured
allowlist.

------------------------------------------------------------------------

## 7. Pricing, sourcing, and administrator responsibilities

### Initial release

Administrators maintain: - Material unit prices. - Material available
quantities. - Estimated procurement lead times. - Product/assembly
pricing rules. - Manufacturing/assembly cost rules. - Packaging
estimates. - Transportation estimates or approximation rules. -
Quotation validity period.

The system calculates a quotation from these approved inputs.

### Provider integrations --- future extension

Live provider research or purchasing integrations are deferred to a
later sprint. Design a clean boundary so the production planner can
eventually receive sourcing estimates from: - Administrator-maintained
values. - Provider APIs. - Approved external websites or sourcing
services.

The initial implementation must not depend on Amazon or any external
supplier website.

------------------------------------------------------------------------

## 8. Frontend and user experience

Use a modern minimalist visual identity: - Off-white/white
backgrounds. - Neutral palette. - Clear typography and generous
whitespace. - Product-focused photography/renders. - Subtle borders and
shadows. - Responsive layouts. - Engineering-oriented but approachable
configurators.

### Customer pages

-   Registration/login.
-   Product dashboard with exactly four products.
-   Product details and configurator.
-   Quotation submission/progress.
-   Quotation history and details.
-   Secure order confirmation page.
-   Order history/status.

### Administrator pages (recommended)

-   Product and parameter management.
-   Material catalog and inventory maintenance.
-   Material prices and procurement estimates.
-   Predefined procedure visibility/management as appropriate.
-   Quotation and order overview.
-   Operational failures and job monitoring.

Procedures remain predefined initially. An administrator procedure
editor is not required in the first release.

### Status updates

Use REST polling initially, for example:

`GET /api/v1/quotations/{quotation_id}/status`

Do not introduce WebSockets or Server-Sent Events unless a demonstrated
user-experience requirement justifies them.

------------------------------------------------------------------------

## 9. Testing strategy

### Database and domain tests

-   Foreign keys and constraints.
-   Product parameter validation.
-   BOM quantity calculations.
-   Material demand aggregation.
-   Price snapshot correctness.
-   Quotation expiration.
-   Reservation transaction safety.

### Production planning tests

At minimum, test: 1. All materials available. 2. All materials missing.
3. Partial stock. 4. Independent chair/table operations running in
parallel. 5. Procurement overlapping with fabrication of another
component. 6. Final assembly waiting for all components. 7. Packaging
after assembly. 8. Transportation after packaging. 9. Invalid cyclic
dependencies. 10. Unknown procurement or transportation estimate.

### CAD integration tests

-   Correct template selected.
-   Parameter names mapped correctly.
-   Model recalculates.
-   Invalid configurations fail safely.
-   PDF corresponds to the submitted configuration.
-   Worker failure/retry does not corrupt canonical templates.

### Workflow integration tests

-   Quotation is created with immutable snapshots.
-   CAD generation begins only after calculation succeeds.
-   Email is sent only after PDF generation succeeds.
-   Email failure can be retried without losing the temporary PDF.
-   Expired quotation cannot be confirmed.
-   Confirmation does not reserve stock twice.
-   Concurrent confirmations cannot over-reserve inventory.
-   Customer cannot access another customer's quotation or order.

Use a mocked CAD worker for most automated backend tests. Reserve real
Inventor integration tests for a controlled Windows environment.

------------------------------------------------------------------------

## 10. Implementation roadmap

The four design phases above are the planning foundation. After
reviewing and approving their deliverables, implement in increments.

  -----------------------------------------------------------------------
  Implementation stage    Main work               Exit criterion
  ----------------------- ----------------------- -----------------------
  0\. CAD feasibility     Automate one Inventor   Repeatable successful
  spike                   template and export PDF proof of concept

  1\. Foundation          Repositories,           Local development works
                          PostgreSQL, migrations, and users can
                          authentication          authenticate

  2\.                     Four products and       Validated
  Catalog/configuration   parameter-driven        configurations can be
                          configurators           submitted

  3\. Production planning BOM, materials, DAG,    Tested parallel
                          procurement and         schedule and delivery
                          schedule                breakdown

  4\. Quotation engine    Administrator pricing   Reproducible quotation
                          and immutable snapshots calculation

  5\. CAD pipeline        PostgreSQL jobs and     Submitted configuration
                          Windows worker          produces correct PDF

  6\. Email               Automatic email,        Customer receives
                          attachment, retry and   complete quotation
                          cleanup                 

  7\. Confirmation/orders Expiration,             Confirmed order
                          confirmation action,    reserves inventory
                          atomic stock            exactly once
                          reservation             

  8\. Hardening           Security, monitoring,   Production-readiness
                          backups, CI/CD          review passed
  -----------------------------------------------------------------------

### Definition of end-to-end success

A customer can register, configure one of the four products, receive an
automatically calculated quotation with a defensible delivery estimate
and matching Inventor-generated PDF, and confirm the order through the
email action. Only then does the system reserve the required materials
and create the order.

------------------------------------------------------------------------

## 11. Open business rules to resolve before production

The architecture can be designed now, but the following values and
policies must be supplied by the business owner rather than invented by
the coding agent:

1.  Quotation validity duration (a configurable default such as 7 days
    can be used during development).
2.  Currency, tax treatment, margin, overhead, and price-rounding rules.
3.  Working days, weekends, holidays, and operating calendar.
4.  Whether material stock is global or separated by location.
5.  How stock discrepancies at confirmation are handled (reject,
    administrator review, or refresh quotation).
6.  Transportation estimation method and destination data requirements.
7.  Whether customer confirmation immediately creates an order or
    creates an order pending administrator review.
8.  Email provider, attachment size constraints, and sender domain.
9.  Exact Inventor versions, template formats, drawing formats, and
    automation/licensing constraints.

## 12. Instructions for the implementation agent

Before coding: 1. Read this plan in full. 2. Inspect the existing
repositories and Inventor assets. 3. Do not invent manufacturing
formulas, prices, lead times, product parameters, or technical drawing
rules. 4. Complete and review the four design phases: ERD, production
planning, backend/API, and GitHub/repository operations. 5. Validate the
Inventor proof of concept early. 6. Present unresolved assumptions and
risks for approval.

During implementation: - Keep PostgreSQL as the only database. - Do not
introduce Redis, MongoDB, or another message broker/database without an
approved architectural reason. - Keep the backend modular and avoid
unnecessary microservices. - Keep CAD execution isolated in the Windows
worker. - Keep the frontend independent of database internals. - Use
`.env`/validated settings correctly and never commit secrets. - Preserve
quotation snapshots. - Never reserve inventory at quotation time. - Make
confirmation, reservations, and background jobs safe against duplicate
execution. - Do not persist PDFs permanently in the initial version. -
Add tests for calculations, parallel scheduling, expiration, and
concurrent reservations. - Document architecture decisions and changes.

**Final architectural principle:** The platform's core value is the
reliable transformation of a customer's parametric configuration into an
administrator-priced, production-aware quotation and a matching
Inventor-generated technical document. Design the database and
production model around that workflow, not around generic e-commerce
conventions.
