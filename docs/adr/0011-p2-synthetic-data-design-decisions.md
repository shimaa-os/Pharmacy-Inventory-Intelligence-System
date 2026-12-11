# ADR-0011: P2 synthetic data design decisions (returns, stock simulation, assortment, time)

## Status
Accepted - 2026-11-19, owner approval of decisions 1-10 below, given after the P2 design
investigation. This ADR also records the earlier approvals A3, B2 and the updated C equation.
ADR-0007 and ADR-0009 are not edited: this ADR extends Q12 and Q23 without rewriting their
historical decisions. It resolves the two P2 design points that ADR-0010 left open (product
distribution over branches and transaction granularity). The items under "Still OPEN or deferred"
and the proposed values are not decided.

## Context
ADR-0010 made the P2 generator parameterized, streaming and reproducible, and left two P2 design
points open. Q12 (ADR-0007) says demand is sales net of returns, but not whether returned goods can
be sold again. The ledger design in `docs/DATABASE_DESIGN.md` has a `return` type and a single
signed `quantity_delta`, with no return condition. ADR-0009 defines reporting completeness for sales
only. The snapshot must reconcile with the ledger (D6), so the generator simulates the inventory
movements.

Terminology: returns are called restockable or non-restockable. The word "sellable" is not used for
returns, because "sellable unit" (Q13, Q24) is the unit of measure.

## Decision

### Approved earlier and preserved
- **A3 - assortment.** Tiers: core 20% of the products, available in 100% of the branches; regular
  50% of the products, 60% of the branches; tail 30% of the products, 20% of the branches. The
  shares are configurable, the distribution is deterministic by seed, and every product is available
  in at least one branch.
- **B2 - transactions.** Daily aggregated `sale` transactions and separate `return` transactions. No
  transaction for a zero-sales day, unless a return exists.
- **C - inventory simulation.** `EndingStock = OpeningStock + Receipts + RestockedUnits -
  SoldUnits`: only restockable returns increase stock. The simulation must not use the system's own
  replenishment policy, so that it does not produce idealized data that hides stockouts.

### Approved in this ADR
1. **Return representation in P2 (business rule).** A P2 return record has `returned_units` and
   `restocked_units`, with `0 <= restocked_units <= returned_units`. Stock increases by
   `restocked_units` only. The permanent database representation is deferred to P4.
2. **Net demand, Q12 (business rule).** Net demand = sold units - returned units, counting all
   returned units whether or not they are restockable. Demand and inventory effect stay separate:
   the demand signal uses `returned_units`, the inventory effect uses `restocked_units`.
3. **Reporting completeness, Q23 and ADR-0009 (business rule).** Returns are part of the daily sales
   reporting scope. A sale or a return without a corresponding `branch_reporting_day` is a
   data-quality inconsistency, handled as ADR-0009 decides for sales (flagged, day excluded from
   averages, transactions kept). ADR-0009 is extended, not rewritten. Clarified by the owner on
   2026-11-20: returns are detected like sales, but the P2 defect injector does not inject returns
   without a reporting record.
4. **Opening stock (structural).** One `adjustment` transaction per assortment pair at
   `period_start`.
5. **Stockouts and lost demand (structural).** Observed sales cannot exceed available stock; partial
   sales are allowed. Lost demand is stored in a separate ground-truth sidecar, not in the inventory
   transaction ledger.
6. **Assortment, D and E (structural).** The assortment is logical P2 output with `chain_id`,
   `branch_id`, `product_id` and `tier`. No permanent assortment table is required in P2. The
   assortment is fixed throughout the period.
7. **Time and period, F and G (structural).** The timestamp anchor of a business date is 12:00
   `Africa/Cairo`. `recorded_at` is after the end of the reported business day. `period_start`,
   `period_end` and `reference_time` come from explicit configuration; the period boundaries are
   inclusive; the system clock is not used for generation. The 12:00 anchor says which business date
   a daily record belongs to; it is not the time of any actual transaction.
8. **Date profiles (configuration).** Fixture: 2026-04-01 through 2026-04-30. Demo: 2026-05-01
   through 2026-10-31. They are explicit profiles, not dynamic date calculations.
9. **Restockable return share (configurable default).** The initial default is 0.70. It is a
   synthetic-data generation parameter, not a claim about the return behaviour of real pharmacies,
   and it stays configurable.
10. **Defect types (scope).** No new defect types are added for sales outside the assortment or for
   returns exceeding sales at this stage. The validators detect these inconsistencies where
   applicable.

### Implementation details (guidance, not owner decisions)
These were proposed in the investigation and can change in the P2 plan without a new ADR, as long as
the decisions above hold.
- Within a business date, events apply in a fixed order: opening adjustment, receipts, sales capped
  by stock, then returns. Restockable returns are available from the next day.
- Each product is placed in `max(1, round(share x branches))` branches of its chain, chosen by seed,
  which meets the "at least one branch" rule.
- Integer-based sampling, `random()` only, explicit ordering and no `hash()` on strings, so the
  output is identical on Windows and Linux.
- The generator does not import the coverage logic of the domain package.

### Proposed values, not approved
Sales probability and units per sale by tier, return probability and its quantity limit,
replenishment interval, lead time, target coverage, missed-order probability, opening stock range
and receipt timing were proposed in the investigation but are not approved here. The P2 plan will
propose them as configurable defaults. None is a business rule, and none states real pharmacy
behaviour.

### Still OPEN or deferred
- **P4:** the permanent representation of the return condition in `inventory_transaction` (for
  example extra columns, a condition field, or a return plus an offsetting write-off), any permanent
  assortment storage, and where data-quality defects are stored (ADR-0009).
- **P5:** negative net daily demand (a day whose returns exceed its sales), stockout-censored
  demand, the Q8 window interpretation and the minimum reported days.
- **Ground-truth sidecar:** its content beyond lost demand (for example data withheld by a reporting
  defect) and whether it is ever loaded into a database are not decided.
- **Time zone database:** the availability of `Africa/Cairo` in CI and Docker is not verified
  (`tzdata` is installed only on Windows in `uv.lock`). Adding a dependency needs owner approval.

## Alternatives
Considered in the investigation and not chosen: for the P2 return representation, one
`return_condition` column with `quantity_delta` equal to the returned units (summing the ledger
would overstate stock) and two separate return types, neither of which limits P4, which decides how
the permanent ledger stores the return condition; netting only restockable returns from demand; a
permanent assortment table in P2; an assortment that changes during the period; individual
transaction records or a hybrid (B1, B3); an end-of-day or midnight timestamp anchor; deriving the
period from the runtime date; new defect types for sales outside the assortment and returns
exceeding sales; injecting returns without a reporting record.

## Consequences
- P2: the generator emits return records with `returned_units` and `restocked_units`, opening
  adjustments, receipts, capped sales, an assortment output and a ground-truth sidecar, from an
  explicit period configuration; its acceptance criteria are in `docs/IMPLEMENTATION_ROADMAP.md`.
- P4: decides how the permanent ledger stores the return condition and whether the assortment is
  stored, and loads a branch before its reporting days.
- P5: builds net demand as sold units minus returned units on reported days, and decides how to
  treat negative net days and demand censored by stockouts.
- ADR-0009 describes a reported day with no sales as zero demand. This ADR refines that for a day
  with returns but no sales: its net demand is negative, not zero, and P5 decides how to treat it.
  ADR-0009 keeps its original text.
- The Q12 clarification and the extension of ADR-0009 are recorded here; ADR-0007 and ADR-0009 keep
  their original text.
- No code is changed by this ADR, and P2 has not started.
- P4 follow-up (2026-12-11, cross-reference only): the P4 parts left open here are decided in
  [ADR-0017](0017-p4-schema-shape-and-deferrals.md) - the permanent return columns and CHECK
  (decision b), the assortment table (decision d) and the data-quality issue table (decision c). This
  ADR's decisions are unchanged.
