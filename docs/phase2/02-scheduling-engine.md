# Phase 2b: Scheduling Engine Specification

Inputs come from [requirements and pricing](01-requirements-and-pricing.md). Graph rules are in [BOM and DAG model](../phase1/02-bom-operations-dag.md).

> Durations and the transport times in examples are **PLACEHOLDER** values (D-08).

## Model

The schedule is computed on the **expanded graph** for one quotation:

- Nodes: active stored operations (`FABRICATION`, `ASSEMBLY`, `PACKAGING`, `TRANSPORTATION`) plus **generated `PROCUREMENT` nodes**, one per material with `missing > 0` (D-04).
- Edges: stored `operation_dependencies`, component input edges (terminal operations of a component to the operation that needs it), and `PROCUREMENT(m)` to every operation that consumes `m`.
- Node duration `D` in working days: `FIXED` uses `duration_days`. `TRANSPORT_RATE` uses `transport_rates.duration_days`. `PROCUREMENT` uses `materials.procurement_lead_time_days`. NULL means **unknown**.
- Unconstrained resources (D-02): independent nodes run in parallel, and component quantity does not change duration.

Packaging and transportation are ordinary nodes with edges from assembly and packaging, so they follow from the graph and are not added as separate duration fields.

## Algorithm (Critical Path Method)

```text
function schedule(graph, calendar, fallbacks):
    validate_dag(graph)                      # raises CYCLE / ORPHAN_EDGE / ... (rules V1-V8)
    order   = topological_order(graph)       # Kahn. Ties broken by node key for determinism
    unknown = []
    for n in order:
        d = n.duration
        if d is NULL:
            if fallbacks has value for n.kind:   d = fallback ; n.used_fallback = true
            else:                                d = NULL ; unknown.append(n)
        n.D = d
    for n in order:                          # ES / EF
        preds = predecessors(n)
        n.ES = 0 if no preds else max(p.EF for p in preds)    # EF of an unknown node is unknown
        n.EF = n.ES + n.D
    total = max(n.EF for n in terminal_nodes)
    critical_path = back-trace from the terminal node with EF == total, following the
                    predecessor with EF == node.ES  (all ties are recorded, one path is chosen deterministically)
    return result
```

Formulas (source plan §2.4): `ES_i = max(EF_j) over predecessors j`, `EF_i = ES_i + D_i`, `ES = 0` without predecessors.

**Unknown propagation:** if any node on the graph has an unknown duration and no fallback, every node downstream has unknown ES and EF. The result is marked `estimate_status = UNAVAILABLE`. The engine also reports `known_lower_bound_days` (unknowns counted as 0) strictly labeled "lower bound, not an estimate". It is never shown as the delivery time.

## Stage breakdown (email and API)

Stage durations in `quotations` are attributed along the **critical path**, so they add up to the total:

```text
stage_duration[type] = sum(D of critical-path nodes of that type)
total = sum over all five stages
```

The snapshot also stores each stage's `first_start` and `last_finish` over all nodes (informational), so overlap is visible: for example procurement may run entirely off the critical path and show 0 in the breakdown while still appearing in the plan.

If several critical paths tie, all are stored. The breakdown uses the one chosen by deterministic ordering (lowest node key at each fork) so the email is reproducible.

## Working-day calendar and delivery date

- Working days: Monday to Friday (A-04). Holidays: none by default. Both are configuration, and the calendar used is stored in `assumptions_snapshot`.
- Offsets are in working days from **Day 0 = start of the first working day on or after the calculation date** (a weekend calculation starts the next Monday).
- Fractional durations are kept in the schedule. For the date, the total is rounded **up** to whole working days.
- Delivery date for total `N` (N > 0): the N-th working day counting the start day as day 1. For `N = 0` it is the start day.
- Transportation duration is counted in working days as an approximation (A-07). The estimate is a planning figure, not a carrier commitment, and the email must say so.

Example: calculated on Wednesday 2026-11-25 with `N = 10`. Working days: Nov 25, 26, 27, 30, Dec 1, 2, 3, 4, 7, 8. The estimated delivery date is **Tuesday 2026-12-08**.

## Fallback policy for unknowns

- Unknown procurement lead time or unknown transport time never becomes zero silently.
- Admins may configure `fallback_duration_days.PROCUREMENT` and `fallback_duration_days.TRANSPORTATION`. When used, the node and the email carry a "based on a default estimate" flag.
- Without a fallback, the quotation moves `CALCULATING` to `REQUIRES_REVIEW` (default policy). An admin supplies the missing value and requests a recalculation.

## Edge cases

| Situation | Behavior |
|---|---|
| No stock for any material | A procurement node for every material. Each is a root node. They run in parallel |
| Partial stock | One procurement node sized to the missing part. Fabrication waits for it, since material arrives as a whole |
| Several operations use one material | One procurement node preceding all consumers (D-04). Demand is aggregated first |
| Components sharing materials | Aggregated at the quotation level. One procurement node |
| Several independent procurement tasks | Run in parallel. Only the longest relevant chain affects the total |
| Missing or invalid dependency | Validation fails (`ORPHAN_EDGE`). The quotation becomes `FAILED`. Never guessed |
| Cyclic definition | Validation fails (`CYCLE`). Blocked at admin save and again at quotation time |
| Zero-duration operation | Allowed. `EF = ES`. It acts as a milestone |
| Unknown lead time or transport rate | Unknown propagation and `UNAVAILABLE`, see above |
| Expired quotation | Assumptions (stock, prices) are no longer current. It can never be confirmed. A new quotation must be requested |
| Skipped operation (condition false) | Removed from the graph and its edges reconnected before scheduling |

## Worked schedule: placeholder table and chair

Graph from [the BOM doc](../phase1/02-bom-operations-dag.md). Durations: T1 5, C1 3, F1 1, F2 (packaging) 1, F3 (transport) 3, procurement of WOOD_CHAIR 2, WOOD_TABLE 3, FASTENERS 1.

Scenario S3 (chair wood missing, others available):

| Node | D | ES | EF |
|---|---|---|---|
| T1 table fabrication | 5 | 0 | 5 |
| P WOOD_CHAIR | 2 | 0 | 2 |
| C1 chair fabrication | 3 | 2 | 5 |
| F1 final assembly | 1 | 5 | 6 |
| F2 packaging | 1 | 6 | 7 |
| F3 transportation | 3 | 7 | 10 |

Components ready: `max(5, 2+3) = 5`. Manufacturing: `5 + 1 = 6` working days (matches source plan §2.3). Total with packaging and transport: **10** working days. Critical path (all ties recorded): T1, F1, F2, F3 and also P, C1, F1, F2, F3. Chosen deterministically (lowest node key at each fork; keys are ids, so with real UUIDs the choice is arbitrary but stable, and it changes only the breakdown, never the total): T1, F1, F2, F3. Breakdown: procurement 0, fabrication 5, assembly 1, packaging 1, transportation 3.

```mermaid
gantt
    title S3 placeholder schedule (day offsets shown as day-of-month)
    dateFormat  YYYY-MM-DD
    axisFormat  %d
    section Table
    T1 Table fabrication (5d)  :t1, 2026-03-01, 5d
    section Chair
    P WOOD_CHAIR procurement (2d) :p1, 2026-03-01, 2d
    C1 Chair fabrication (3d)     :c1, after p1, 3d
    section Final
    F1 Final assembly (1d)  :f1, after t1, 1d
    F2 Packaging (1d)       :f2, after f1, 1d
    F3 Transportation (3d)  :f3, after f2, 3d
```

## Required test scenarios (expected results)

Using the placeholder durations above. "Total" is working days.

| # | Scenario | Setup | Expected |
|---|---|---|---|
| 1 | All materials available | No procurement nodes | T1 0-5, C1 0-3, F1 5-6, F2 6-7, F3 7-10. Total **10** |
| 2 | All materials missing | P_table 3, P_chair 2, P_fasteners 1 as roots | T1 3-8, C1 2-5, F1 8-9 (max of 8, 5, 1), F2 9-10, F3 10-13. Total **13** |
| 3 | Partial stock | Chair wood partly missing, same as S3 | Total **10**. Procurement sized to the missing amount only |
| 4 | Independent components in parallel | Scenario 1 | Components ready at `max(5,3) = 5`, not 8 |
| 5 | Procurement overlaps another component's fabrication | Scenario S3 | P_chair (0-2) overlaps T1 (0-5) |
| 6 | Final assembly waits for all components | WOOD_CHAIR lead time 6 | P_chair 0-6, C1 6-9, F1 starts at **9** (not 5), F2 10-11, F3 11-14. Total **14** |
| 7 | Packaging after assembly | Any scenario | `F2.ES >= F1.EF` in every run (property test) |
| 8 | Transportation after packaging | Any scenario | `F3.ES >= F2.EF` in every run (property test) |
| 9 | Invalid cyclic dependency | A to B and B to A | `CYCLE` error, no schedule, quotation `FAILED` |
| 10 | Unknown procurement or transport | WOOD_CHAIR lead time NULL, no fallback | `UNAVAILABLE`, no delivery date, quotation `REQUIRES_REVIEW`, lower bound 10 shown only as a lower bound |

Extra cases: 11 fallback of 4 days for the unknown chair lead time gives P 0-4, C1 4-7, F1 7-8, F2 8-9, F3 9-12, total **12**, flagged as fallback. 12 packaging duration 0 in scenario 1 gives F2 6-6, F3 6-9, total **9**. 13 no `transport_rates` row for the destination gives `UNAVAILABLE`. 14 a weekend calculation date starts Day 0 on the following Monday. 15 property test: for random DAGs, every node satisfies `EF >= ES`, and `ES >=` the `EF` of each of its predecessors.

## Open assumptions

A-04 calendar, A-07 transport estimate method, D-01 working-day durations, D-02 unconstrained capacity, D-04 one procurement node per material.
