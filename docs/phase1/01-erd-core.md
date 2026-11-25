# Phase 1a: Core ERD and Data Dictionary (identity, catalog, materials)

DDL reference: [`schema.sql`](schema.sql). Conventions: [01-glossary-and-conventions.md](../01-glossary-and-conventions.md).

## ER diagram

```mermaid
erDiagram
    users ||--o{ material_prices : "created_by"
    users ||--o{ pricing_parameters : "created_by"
    users ||--o{ admin_audit_log : "actor"
    products ||--o{ product_parameters : "has"
    materials ||--o{ material_prices : "price history"

    users {
        uuid id PK
        text email UK
        text role
        bool is_active
    }
    products {
        uuid id PK
        text code UK
        text product_type
        text inventor_template_id
        bool is_active
    }
    product_parameters {
        uuid id PK
        uuid product_id FK
        text name
        text data_type
        text inventor_parameter_name
    }
    materials {
        uuid id PK
        text code UK
        numeric on_hand_quantity
        numeric reserved_quantity
        numeric procurement_lead_time_days
    }
    material_prices {
        uuid id PK
        uuid material_id FK
        numeric unit_price
        timestamptz effective_from
    }
    pricing_parameters {
        uuid id PK
        text key
        numeric value
        timestamptz effective_from
    }
    transport_rates {
        uuid id PK
        char country_code
        text region_code
        numeric duration_days
        numeric price
    }
    admin_audit_log {
        uuid id PK
        uuid actor_user_id FK
        text entity_type
        jsonb before_value
        jsonb after_value
    }
```

## Data dictionary

### `users`

| Column | Type | Null | Default | Constraint | Purpose |
|---|---|---|---|---|---|
| id | UUID | no | `gen_random_uuid()` | PK | Identifier |
| name | TEXT | no | | | Display name |
| email | TEXT | no | | unique on `lower(email)` | Login and delivery address |
| password_hash | TEXT | no | | | Argon2id (or bcrypt) hash, never plaintext |
| role | TEXT | no | `CUSTOMER` | `CUSTOMER` or `ADMIN` | Authorization |
| is_active | BOOLEAN | no | true | | Soft disable |
| created_at, updated_at | TIMESTAMPTZ | no | `now()` | `updated_at` set by trigger | Audit |

### `refresh_tokens`

| Column | Type | Null | Constraint | Purpose |
|---|---|---|---|---|
| id | UUID | no | PK | |
| user_id | UUID | no | FK to users, CASCADE | Owner |
| family_id | UUID | no | indexed | Groups tokens from one login. Reuse of a replaced token revokes the whole family |
| token_hash | BYTEA | no | unique | SHA-256 of the random token. The raw token lives only in the cookie |
| expires_at | TIMESTAMPTZ | no | `> created_at` | |
| used_at, revoked_at | TIMESTAMPTZ | yes | | Set on rotation or logout |
| created_at | TIMESTAMPTZ | no | | |

### `products`

| Column | Type | Null | Default | Constraint | Purpose |
|---|---|---|---|---|---|
| id | UUID | no | generated | PK | |
| code | TEXT | no | | unique | Stable business code, for example `INTERIOR_STUDY` |
| name, description, category | TEXT | name no | | | Catalog text |
| product_type | TEXT | no | `SELLABLE` | `SELLABLE` or `COMPONENT` | Dashboard shows only active `SELLABLE`. `COMPONENT` rows are reusable sub-products (for example a chair) and are not purchasable |
| image_reference | TEXT | yes | | | Image key or URL |
| inventor_template_id | TEXT | yes | | required for `SELLABLE` | Logical id resolved by the CAD worker allowlist. Never a filesystem path |
| inventor_template_version | TEXT | yes | | | Template version used in the job contract |
| is_active | BOOLEAN | no | true | | |
| created_at, updated_at | TIMESTAMPTZ | no | `now()` | | |

### `product_parameters`

| Column | Type | Null | Constraint | Purpose |
|---|---|---|---|---|
| id | UUID | no | PK | |
| product_id | UUID | no | FK to products, **ON DELETE CASCADE** | Parameters die with the product |
| name | TEXT | no | `^[a-z][a-z0-9_]*$`, unique per product | Stable key used in configuration JSON and formulas |
| display_name | TEXT | no | | UI label |
| inventor_parameter_name | TEXT | yes | | Inventor parameter name (mapping defined once, here) |
| data_type | TEXT | no | `NUMBER`, `INTEGER`, `ENUM`, `BOOLEAN` | Type system below |
| default_value | JSONB | yes | | Typed default |
| min_value, max_value | NUMERIC(18,4) | yes | `min <= max`, only for `NUMBER` and `INTEGER` | Numeric limits |
| step_value | NUMERIC(18,4) | yes | `> 0` | Allowed increment |
| unit | TEXT | yes | | For example `mm` |
| options | JSONB | yes | required array when `ENUM` | `[{"value":"oak","label":"Oak"}]` |
| is_required | BOOLEAN | no | | |
| display_order | INTEGER | no | | UI ordering |

### `materials`

| Column | Type | Null | Constraint | Purpose |
|---|---|---|---|---|
| id | UUID | no | PK | |
| code | TEXT | no | unique | Business code |
| name, description | TEXT | name no | | |
| unit | TEXT | no | | Unit of measure for quantities and prices |
| on_hand_quantity | NUMERIC(18,4) | no | `>= 0` | Physical stock (admin-maintained) |
| reserved_quantity | NUMERIC(18,4) | no | `>= 0` and `<= on_hand_quantity` | Sum of `ACTIVE` reservations. Updated only in the confirmation transaction |
| procurement_lead_time_days | NUMERIC(8,2) | yes | `>= 0` | Working days. **NULL means unknown, never zero** |
| is_active | BOOLEAN | no | | |
| created_at, updated_at | TIMESTAMPTZ | no | | |

Available quantity = `on_hand_quantity - reserved_quantity`.

### `material_prices` (append-only, effective-dated)

| Column | Type | Null | Constraint | Purpose |
|---|---|---|---|---|
| id | UUID | no | PK | |
| material_id | UUID | no | FK RESTRICT | |
| unit_price | NUMERIC(18,4) | no | `>= 0` | Price per material unit |
| currency | CHAR(3) | no | `^[A-Z]{3}$` | ISO 4217 (A-02) |
| effective_from | TIMESTAMPTZ | no | unique with material_id | Start of validity |
| created_by | UUID | no | FK to users RESTRICT | Who set it |
| note | TEXT | yes | | Reason |
| created_at | TIMESTAMPTZ | no | | |

Rows are never updated. A price change inserts a new row. The current price is the row with the greatest `effective_from <= now()`. A quotation copies the price it used into `quotation_materials.unit_price`.

### `pricing_parameters` (append-only, effective-dated)

Key/value inputs for the pricing formula (labor rates, overhead, margin, tax). See [pricing](../phase2/01-requirements-and-pricing.md). Same append-only rule as `material_prices`. **No values are provided by this design (A-03).**

### `transport_rates`

| Column | Type | Null | Purpose |
|---|---|---|---|
| country_code | CHAR(2) | no | ISO 3166-1 alpha-2 destination |
| region_code | TEXT | yes | Optional finer destination. A row with a NULL region is the country default |
| duration_days | NUMERIC(8,2) | yes | Working days. NULL means unknown, so the estimate is unavailable |
| price | NUMERIC(18,2) | yes | Shipping charge if admins define one |
| currency, is_active, updated_at | | | |

Unique on `(country_code, COALESCE(region_code,''))`. Lookup order: exact country and region, then country default, then "estimate unavailable" (A-07).

### `admin_audit_log`

Append-only record of admin changes to catalog, prices, stock and rates: actor, action, entity type and id, before and after JSON, timestamp. Written by the service layer in the same transaction as the change.

## Parameter type system and validation rules

| `data_type` | Accepted JSON value | Validation |
|---|---|---|
| `NUMBER` | number | `min_value <= v <= max_value`. If `step_value`, `(v - min_value)` must be a multiple of it |
| `INTEGER` | integer | Same as `NUMBER`, plus integer check |
| `ENUM` | string | Must equal one `options[].value` |
| `BOOLEAN` | true or false | None |

Rules:

1. Required parameters must be present. Optional ones fall back to `default_value`.
2. Unknown keys in a submitted configuration are rejected.
3. Validation runs on the backend always. The frontend validates the same rules from the parameter definitions for usability only.
4. Numbers use decimal arithmetic. The normalized configuration stores canonical values (for example `"1200"` converted to `1200`).
5. Cross-parameter constraints (for example "depth must be less than width") are **not** in the first version. They would be added as restricted boolean expressions using the grammar in [BOM and DAG model](02-bom-operations-dag.md).

## Design decisions recorded

- Stock is a single global location (A-05): quantities sit directly on `materials`. A future `inventory_locations` table would move them out.
- `reserved_quantity` is a maintained counter so that the confirmation transaction can lock one row per material and check availability. Reservation rows remain the audit source. A reconciliation query (`SUM(quantity) WHERE status='ACTIVE'` per material) must equal `reserved_quantity`.
- Providers and `material_providers` are deferred (source plan §1.3). A sourcing interface will feed lead times later.

## Review checklist

- [x] Every FK has an explicit delete behavior (CASCADE for owned children, RESTRICT for referenced master data).
- [x] Nonnegative CHECKs on stock, reserved, prices, quantities, durations.
- [x] No floating-point type is used for money or quantities.
- [x] All timestamps are `TIMESTAMPTZ`.
- [x] Price and pricing-parameter history is append-only.
