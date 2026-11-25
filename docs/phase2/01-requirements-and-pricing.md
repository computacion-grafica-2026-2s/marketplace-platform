# Phase 2a: Material Requirements, Aggregation and Pricing

Data model: [Phase 1](../phase1/). Next: [scheduling](02-scheduling-engine.md).

> **All numbers here are PLACEHOLDER values for worked examples.** Business-controlled inputs are marked `[A-03]` (pricing rules owned by the business) and must not be coded as fixed constants.

## Principles

1. **Quotation-stage stock is informational.** Calculating a quotation never writes to `materials`, `inventory_reservations` or any stock field.
2. Demand is **aggregated at the quotation level** before comparing with stock. Two components needing the same material do not each "see" the full stock.
3. The calculation reads a **consistent view** of master data (prices, stock, lead times, pricing parameters, transport rates) and copies what it used into the snapshots.
4. The server computes everything. Client-supplied prices or quantities are ignored.

## Algorithm: material requirements

Inputs: validated configuration `cfg`, product `P`, current master data.

```text
function compute_requirements(P, cfg):
    graph       = expand_product(P, cfg)         # see below
    demand      = {}                              # material_id -> Decimal
    for op in graph.operations:                   # only active operations after condition evaluation
        for om in op.materials:
            q = evaluate(om.quantity_formula, params=cfg)    # per one unit of the owning component
            require q >= 0 and finite
            demand[om.material_id] += q * op.multiplicity    # multiplicity applied once, here
    rows = []
    for m, required in demand:
        available = max(0, m.on_hand_quantity - m.reserved_quantity)      # informational
        planned   = min(required, available)
        missing   = max(0, required - available)
        rows.append({m, required, available, planned, missing,
                     lead_time = m.procurement_lead_time_days,            # NULL stays NULL
                     unit_price = current_price(m, now)})
    return rows
```

`expand_product(P, cfg)`:

1. Collect `P`'s active operations. Drop operations whose `condition_expr` evaluates false and reconnect their edges.
2. For each active `product_components` row, evaluate `quantity_formula` to get `multiplicity`. Recursively expand `component_product_id` (guard against cycles, rule V7). Each operation of that component carries the component multiplicity (and the product of multiplicities when nested).
3. Operation duration is **not** multiplied (D-02). Material demand is multiplied.
4. Return nodes and edges (including component input edges: every terminal operation of a component to each operation that lists that component).

Missing quantity for material `m`:

```text
Q_missing(m) = max(0, Q_required(m) - Q_available(m))
```

`Q_available` is `on_hand_quantity - reserved_quantity` read at calculation time and stored in `quotation_materials.stock_available_quantity`. If a material has an inactive row, a missing price or a failed formula, the calculation fails with `FAILED` and a safe reason.

### Procurement tasks

For every material with `missing > 0`, the scheduler adds one generated node `P(material)` (D-04) with duration `procurement_lead_time_days` (NULL stays unknown), preceding every operation that consumes the material. See [scheduling](02-scheduling-engine.md).

### Worked examples (PLACEHOLDER)

Product: interior study furniture, `table_width = 1200`, one table, one chair. Requirements per the [placeholder BOM](../phase1/02-bom-operations-dag.md): WOOD_TABLE `1200 x 0.01 = 12` kg, WOOD_CHAIR `4` kg, FASTENERS `16` units.

| Case | WOOD_TABLE stock | WOOD_CHAIR stock | FASTENERS stock | Required (T / C / F) | Planned (T / C / F) | Missing (T / C / F) |
|---|---|---|---|---|---|---|
| E1 all available | 100 | 10 | 500 | 12 / 4 / 16 | 12 / 4 / 16 | 0 / 0 / 0 |
| E2 none available | 0 | 0 | 0 | 12 / 4 / 16 | 0 / 0 / 0 | 12 / 4 / 16 |
| E3 partial | 100 | 1.5 | 500 | 12 / 4 / 16 | 12 / 1.5 / 16 | 0 / 2.5 / 0 |
| E4 reserved stock excluded | on_hand 100, reserved 95 | 10 | 500 | 12 / 4 / 16 | 5 / 4 / 16 | 7 / 0 / 0 |

Shared material (E5): two operations each consume material `X` (3 and 5 units), stock 6. Aggregated demand is 8, planned 6, missing **2**. Evaluating each operation against the full stock separately would give `max(0,3-6) + max(0,5-6) = 0` missing, which is wrong. One procurement task for 2 units results.

Component multiplicity (E6): the chair component has `quantity_formula = '4'` and its material formula is `4` kg per chair. Demand is `4 x 4 = 16` kg, because the multiplicity is applied once by the engine and the formula itself describes one unit.

## Pricing model

The business controls every rate, margin, tax and rounding rule (A-03). The design fixes the **structure** and the **audit trail**. Nothing is hardcoded.

```text
C_total = C_materials + C_manufacturing + C_assembly + C_additional
```

| Line | Definition (structure) | Inputs | Owner |
|---|---|---|---|
| C_materials | Sum over materials of `required_quantity x unit_price`. Priced on the **required** quantity regardless of stock | `material_prices` | Admin |
| C_manufacturing | Sum over active `FABRICATION` operations of `duration_days x rate` `[A-03]` | `pricing_parameters` key `labor_rate_per_day.FABRICATION` | Business |
| C_assembly | Same for `ASSEMBLY` operations | key `labor_rate_per_day.ASSEMBLY` | Business |
| C_additional | Packaging cost, transport price from `transport_rates.price`, overhead, margin, tax, each as a separate named line `[A-03]` | keys `labor_rate_per_day.PACKAGING`, `overhead_percent`, `margin_percent`, `tax_percent` | Business |

The "duration x rate" operation costing is a **proposed structure**, since the business has not defined labor costing. If the business supplies a different method, only the pricing module changes, because the inputs, snapshot and audit trail stay the same.

Rules:

- Each pricing line is computed with `Decimal`. Intermediate values keep full precision. **Rounding happens once** on the final total, half-up to 2 decimals (A-03 default).
- Any missing pricing parameter used by a line is treated as **not configured**. Default placeholders are `0` and the quotation snapshot records `"pricing_configured": false`, so admins can see a quote was computed without real rates.
- A missing material price fails the calculation (`FAILED`, reason `MATERIAL_PRICE_MISSING`). It is never treated as zero.
- `pricing_snapshot` stores: line items, every parameter key and value used with its `effective_from`, every material price used, currency, rounding rule, and the rule version identifier.
- The email shows the cost breakdown "as appropriate". Which lines are customer-visible is a business decision (open question for the owner).

### Worked pricing example (PLACEHOLDER rates)

Case E2-like inputs with the stock from E1 (no missing), illustrative values:

| Item | Value |
|---|---|
| Prices per unit | WOOD_TABLE 2.50, WOOD_CHAIR 3.00, FASTENERS 0.10 |
| C_materials | `12 x 2.50 + 4 x 3.00 + 16 x 0.10 = 30.00 + 12.00 + 1.60 = 43.60` |
| Rates per day | FABRICATION 20, ASSEMBLY 20, PACKAGING 10 |
| C_manufacturing | T1 5 d + C1 3 d = 8 d, `8 x 20 = 160.00` |
| C_assembly | F1 1 d, `1 x 20 = 20.00` |
| Packaging | F2 1 d, `1 x 10 = 10.00` |
| Transport price | 15.00 (from `transport_rates`) |
| Overhead, margin, tax | 0 percent |
| **C_total** | `43.60 + 160.00 + 20.00 + 10.00 + 15.00 = 248.60` |

Rounding: `248.60` stays `248.60`. With a 12.5 percent margin it would be `248.60 x 1.125 = 279.675`, rounded half-up to `279.68`.

Pytest-style case tables for the future implementation: E1 to E6 above (requirements) and this pricing example, plus: missing price fails; zero-valued parameters flagged as `pricing_configured=false`; changing a price after quotation does not change the stored snapshot.

## Snapshot contents (what "immutable" means)

| Stored in | Content |
|---|---|
| `quotations.configuration` | Normalized configuration |
| `quotations.pricing_snapshot` | Lines, parameters, price rows used, rounding, currency |
| `quotations.production_schedule_snapshot` | Expanded graph, durations, ES/EF, critical path, calendar, unknowns |
| `quotations.assumptions_snapshot` | Validity days, working calendar, policy flags (A-06, A-08), fallback settings |
| `quotation_materials` | Required, available, planned, missing, lead time, unit price per material |

## Open assumptions

A-02 currency, A-03 rates, margin, tax and rounding, A-05 stock model. The costing structure above needs business confirmation.
