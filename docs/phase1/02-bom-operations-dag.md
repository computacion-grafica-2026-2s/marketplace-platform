# Phase 1b: BOM, Operations and DAG Model

DDL reference: [`schema.sql`](schema.sql), sections 4. Scheduling use: [scheduling engine](../phase2/02-scheduling-engine.md).

> All names, quantities, durations and materials below are **PLACEHOLDER** data for illustration (D-08).

## ERD

```mermaid
erDiagram
    products ||--o{ product_components : "parent_product_id"
    products ||--o{ product_components : "component_product_id (optional)"
    products ||--o{ production_operations : "owns"
    product_components ||--o{ production_operations : "internal component ops"
    production_operations ||--o{ operation_dependencies : "predecessor"
    production_operations ||--o{ operation_dependencies : "successor"
    production_operations ||--o{ operation_component_inputs : "requires"
    product_components ||--o{ operation_component_inputs : "component finished"
    production_operations ||--o{ operation_materials : "consumes"
    materials ||--o{ operation_materials : "used by"

    product_components {
        uuid id PK
        uuid parent_product_id FK
        uuid component_product_id FK "nullable"
        text name
        text quantity_formula
    }
    production_operations {
        uuid id PK
        uuid product_id FK
        uuid product_component_id FK "nullable"
        text operation_type
        text duration_source
        numeric duration_days "NULL = unknown"
        text condition_expr
    }
    operation_dependencies {
        uuid predecessor_operation_id FK
        uuid successor_operation_id FK
    }
    operation_component_inputs {
        uuid operation_id FK
        uuid product_component_id FK
    }
    operation_materials {
        uuid operation_id FK
        uuid material_id FK
        text quantity_formula
    }
```

## Ownership rule (no duplicated BOM source)

| Concept | Stored in | Meaning |
|---|---|---|
| Reusable component | `products` with `product_type = COMPONENT`, linked by `product_components.component_product_id` | A sub-product with its own operations and materials. It can be reused by several parents |
| Internal component | `product_components` with `component_product_id = NULL` | A part that exists only inside one parent. Its operations set `production_operations.product_component_id` |
| Material consumed | `operation_materials` **only** | Materials belong to the operation that consumes them. There is no second material list on products or components |
| Component multiplicity | `product_components.quantity_formula` | How many copies of the component the parent needs. It multiplies material demand, not duration (D-02) |

Rule: **a material appears in the BOM only through an operation.** Product-level material totals are always derived, never stored.

Operation ownership: an operation is owned by exactly one product (`product_id`). It is a "final" operation of that product when `product_component_id IS NULL`. If a parent needs a catalog component to be finished, an `operation_component_inputs` row links the parent's operation to the component row, meaning "all terminal operations of that component product must finish first".

Stored operation types are `FABRICATION`, `ASSEMBLY`, `PACKAGING`, `TRANSPORTATION`. `PROCUREMENT` activities are generated per quotation (D-03). This differs from the source plan's list of stored types and is deliberate: procurement depends on stock at quotation time.

## Quantity and condition formula format

Formulas are text in a **restricted expression language**, parsed by a custom parser. They are never passed to `eval` or any general interpreter.

```
expr     := term (('+' | '-') term)*
term     := factor (('*' | '/') factor)*
factor   := NUMBER | IDENT | 'p.' IDENT | '(' expr ')' | FUNC '(' expr (',' expr)* ')' | '-' factor
FUNC     := 'min' | 'max' | 'ceil' | 'floor' | 'round'
boolean  := expr (('<'|'<='|'>'|'>='|'=='|'!=') expr) | boolean ('and'|'or') boolean | 'not' boolean | 'p.' IDENT
```

- Variables: `p.<parameter_name>` for validated configuration values (booleans evaluate as 1 and 0 in arithmetic). Component multiplicity is **not** a variable. The engine multiplies each material quantity by the owning component's multiplicity once, so a formula always describes one unit of its component.
- All arithmetic uses `Decimal`. Division by zero, unknown identifiers, negative results and non-finite values are evaluation errors that fail the quotation with `FAILED` and a safe reason.
- Formula validity is checked when an admin saves the formula (parse plus a test evaluation using the parameter defaults), and again at quotation time.
- `condition_expr` (boolean) decides whether an operation is active for a configuration. A skipped operation is removed from the graph and its dependency edges are reconnected (predecessors of the skipped node are joined to its successors).

## DAG validation rules

Run when admins save procedure data and as a startup/seed check. The same validator runs at quotation time on the expanded graph.

| # | Rule | Failure |
|---|---|---|
| V1 | No self-edge (also a DB CHECK) | `CYCLE` |
| V2 | No cycles in the expanded graph (Kahn's algorithm: if processed count < node count, a cycle exists) | `CYCLE` with the node names on the cycle |
| V3 | Both ends of every edge exist and are active | `ORPHAN_EDGE` |
| V4 | Edges join operations within the same product, or an operation to a component through `operation_component_inputs`. No direct edges across products | `CROSS_PRODUCT_EDGE` |
| V5 | A `SELLABLE` product has at least one terminal operation, and exactly one `TRANSPORTATION` terminal after `PACKAGING` | `NO_TERMINAL` or `BAD_TERMINAL` |
| V6 | Every `FIXED` operation has a duration or an explicit NULL (unknown). NULL is allowed, flagged, and makes the estimate unavailable | `UNKNOWN_DURATION` (warning) |
| V7 | A component product is not part of itself directly or indirectly (component graph is also acyclic) | `COMPONENT_CYCLE` |
| V8 | Every formula parses and references only existing parameters | `BAD_FORMULA` |

## Worked placeholder data: interior study furniture (table and chair)

Source plan §2.3 example. Durations match the example in the plan. This is **not** real manufacturing data.

Products: `INTERIOR_STUDY` (SELLABLE), `TABLE` (COMPONENT), `CHAIR` (COMPONENT).

Components of `INTERIOR_STUDY`:

| Name | component_product | quantity_formula |
|---|---|---|
| table | TABLE | `1` |
| chair | CHAIR | `1` |

Materials (PLACEHOLDER stock and lead times):

| Code | Unit | On hand | Lead time (days) |
|---|---|---|---|
| WOOD_TABLE | kg | 100 | 3 |
| WOOD_CHAIR | kg | 0 | 2 |
| FASTENERS | unit | 500 | 1 |

Operations:

| Id | Product | Name | Type | Duration (days) | Consumes |
|---|---|---|---|---|---|
| T1 | TABLE | Table fabrication | FABRICATION | 5 | WOOD_TABLE: `p.table_width * 0.01` (PLACEHOLDER formula) |
| C1 | CHAIR | Chair fabrication | FABRICATION | 3 | WOOD_CHAIR: `4` |
| F1 | INTERIOR_STUDY | Final assembly | ASSEMBLY | 1 | FASTENERS: `16` |
| F2 | INTERIOR_STUDY | Packaging | PACKAGING | 1 (PLACEHOLDER) | |
| F3 | INTERIOR_STUDY | Transportation | TRANSPORTATION | from `transport_rates` | |

Edges and inputs:

| Kind | From | To |
|---|---|---|
| component input | component `table` | F1 |
| component input | component `chair` | F1 |
| dependency | F1 | F2 |
| dependency | F2 | F3 |

Expanded graph for the quotation (chair material missing, so a generated procurement task `P(WOOD_CHAIR)`, 2 days, precedes C1):

```mermaid
flowchart LR
    T1[T1 Table fabrication 5d] --> F1[F1 Assembly 1d]
    P[P WOOD_CHAIR procurement 2d] --> C1[C1 Chair fabrication 3d]
    C1 --> F1
    F1 --> F2[F2 Packaging 1d]
    F2 --> F3[F3 Transportation]
```

The other three sellable products (`EXTERIOR_STUDY`, `MUSIC_BOX`, `DRONE_CHASSIS`) get the same structure in seed data, each with **placeholder** parameters, components and operations to be replaced by real values. A parameter example (PLACEHOLDER): `INTERIOR_STUDY.table_width`, NUMBER, 800 to 2000 mm, step 10, default 1200, Inventor parameter `Table_Width`.

## Validator test cases

| Case | Graph | Expected |
|---|---|---|
| G1 valid chain | A to B to C | OK, order A, B, C |
| G2 valid parallel | A to C, B to C | OK, A and B parallel |
| G3 self edge | A to A | `CYCLE` (also blocked by CHECK) |
| G4 two-node cycle | A to B, B to A | `CYCLE` naming A, B |
| G5 long cycle | A to B to C to A | `CYCLE` naming A, B, C |
| G6 orphan edge | edge to an inactive operation | `ORPHAN_EDGE` |
| G7 cross-product edge | op of TABLE to op of CHAIR directly | `CROSS_PRODUCT_EDGE` |
| G8 component cycle | TABLE contains CHAIR, CHAIR contains TABLE | `COMPONENT_CYCLE` |
| G9 unknown duration | operation with NULL duration | OK with `UNKNOWN_DURATION` warning |
| G10 bad formula | `p.missing * 2` | `BAD_FORMULA` |
| G11 skipped operation | optional op skipped by condition | edges reconnected, still acyclic |
| G12 no terminal | graph with no sink after skip | `NO_TERMINAL` |
