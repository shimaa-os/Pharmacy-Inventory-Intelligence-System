# P2 implementation plan — Synthetic Data Generator & Defect Injector

**Status: IMPLEMENTED; awaiting owner sign-off.** Batches A to D were implemented and merged as pull
requests #18 to #21, and pull request #22 added acceptance tests (section 11). P2 is not signed off or
closed. This document records the owner-approved decisions of 2026-11-20 (including the acceptance of the
independent review's recommendations, section 2.1) and the plan built on them. Sections 1 to 10 keep the
plan as it was approved, with three marked updates (the return rule in section 5, the status of the
sidecar proposal in section 4.6 and the status notes at the end of section 10); section 11 records what
was implemented, the evidence and the differences. It is not an ADR. It does not change ADR-0005,
ADR-0007, ADR-0009, ADR-0010 or ADR-0011, or decisions A3, B2 and C; where it adds detail, the ADRs keep
their original text. The decisions taken while implementing are recorded in
[ADR-0012](../adr/0012-p2-implementation-decisions.md).

Related documents: [ADR-0005](../adr/0005-framework-independent-domain.md),
[ADR-0007](../adr/0007-p0-business-rules-and-scope.md),
[ADR-0009](../adr/0009-branch-reporting-day.md),
[ADR-0010](../adr/0010-dataset-size-vs-supported-scale.md),
[ADR-0011](../adr/0011-p2-synthetic-data-design-decisions.md),
[ADR-0012](../adr/0012-p2-implementation-decisions.md),
[DATABASE_DESIGN.md](../DATABASE_DESIGN.md), [IMPLEMENTATION_ROADMAP.md](../IMPLEMENTATION_ROADMAP.md).

Terms used below: **approved** = approved by the owner; **initial default** = an approved starting value
of a configurable synthetic-data parameter (never a business rule); **proposal** = suggested here and
not yet approved.

## 1. Scope

In scope: a stdlib-only synthetic data generator, a defect injector, a data-quality report, fixtures and
a management command (development tooling only).

Out of scope for P2: writing to a database, migrations, an API, Docker changes, loading data (P4),
new dependencies, and anything the generator would share with production code paths
(`docs/ARCHITECTURE_PROPOSAL.md` section 3: the generator must not be imported by production code).

Gate (Q16, owner, 2026-11-20): P2 uses only fully synthetic data: no real patient, prescription, chain,
pharmacy or supplier data and no real drug or active-substance names. If a need for any of them appears,
Q16 becomes blocking and P2 stops for the owner's decision.

## 2. Approved decisions (owner, 2026-11-20)

| # | Decision |
|---|---|
| 1 | Code location: `backend/apps/datagen/generator/`, Python standard library only, with an AST allowlist test that forbids importing `domain`, `apps` or `config` |
| 2 | Output: one CSV per entity; the ledger split per branch; plus `manifest.json` |
| 3 | Golden testing: SHA-256 values with a fixed, expected golden manifest stored in the repository |
| 4 | Product names: clearly synthetic, not real drug names |
| 5 | Simulation defaults in this plan stay configurable synthetic defaults, not business rules |
| 6 | Defect rates stay configurable defaults, not business rules |
| 7 | Late reporting: initial default 3% of reported branch-days, delayed by 1 to 3 days; a delay is a normal case, not a defect |
| 8 | `ZoneInfo("Africa/Cairo")` is tested on Linux CI first. No `tzdata` or any other dependency is added without a separate approval |
| 9 | Four PRs: A, then B, then C, then D, with the agreed review, CI and merge gates |
| 10 | Catalog: about 300 ingredients, about 10% compound products, with structured groups that help P6 find alternatives |

Gates for every PR: implement (unstaged), independent read-only review, commit, push and PR, CI check,
merge. Each step needs the owner's explicit go-ahead.

### 2.1 Clarifications from the independent review (owner accepted the recommendations, 2026-11-20)

| # | Clarification |
|---|---|
| R1 | The injection of "sales without a reporting record" only picks branch-days that have sales and **no returns**, so a return never loses its reporting record through injection. A test checks this after injection |
| R2 | The `recorded_at` rule tied to the report receipt time applies to `sale` and `return` rows only. `receipt` and `adjustment` rows have their own `recorded_at`, after the end of their business day, and do not depend on the day's reporting row. A branch that stops reporting (defect) is silent: no rows of any type after its stop date |
| R3 | A row whose `recorded_at` would be after `reference_time` is not written to the observed output. It goes to the ground truth as "not yet received". So a report that would arrive after `reference_time` leaves its business day "not reported" at that time |
| R4 | The number of ingredients is set per profile: about 300 for the demo profile and a smaller number for the fixture profile (about 30, to be set in the profile configuration in batch A) |
| R5 | Ingredient names are synthetic too, not only product names: no real drug or active-substance names (owner, 2026-11-20). The matching of alternatives (Q6) works on the structured fields, not on the names |

The other review findings are corrections of wording and of the plan (sections 3 to 9), not decisions.

Decisions that remain approved from before and are preserved: A3 (tier assortment), B2 (daily aggregated
`sale` and separate `return` transactions), C (daily inventory simulation), ADR-0011 decisions 1-10,
Q12 and Q23, and the restockable / non-restockable terminology.

## 3. Equations (unchanged, ADR-0011)

- `EndingStock = OpeningStock + Receipts + RestockedUnits - SoldUnits`, where `RestockedUnits` are the
  `restocked_units` of the returns (called "restocked returns" in some wording).
- `net_demand = sold_units - returned_units`, counting all returned units, restockable or not.
- `0 <= restocked_units <= returned_units`. Inventory effect and demand signal stay separate.

## 4. Technical design

### 4.1 Package (module names are proposals)

```
backend/apps/datagen/generator/   stdlib only; no import of domain, apps or config
    config.py      frozen dataclasses, profiles (fixture, demo, scale), validation
    rng.py         seed derivation and integer sampling helpers
    catalog.py     chains, branches, ingredients, products, suppliers
    assortment.py  tiers and per-branch availability
    simulation.py  daily inventory and demand simulation (streaming per branch)
    reporting.py   branch reporting days, occurred_at, recorded_at
    defects.py     injector and detectors
    writers.py     CSV and manifest writers
backend/apps/datagen/management/commands/generate_synthetic_data.py
backend/tests/datagen/            database-free tests and the golden manifest
```

The AST allowlist test follows ADR-0005 but is stricter: only the standard library and the generator's
own modules may be imported. This also enforces ADR-0011: the generator does not import the domain's
coverage logic and does not read the Q7 thresholds.

### 4.2 Determinism (same seed and configuration, same output, on Windows and Linux)

- A sub-seed per entity from `hashlib.sha256` over (seed, entity kind, keys). Python's `hash()` on
  strings is never used.
- `random.Random(seed_int)` using `random()` and `getrandbits()` only; sampling uses integer arithmetic.
  Shares are integers (permille), so no floating-point value decides a count.
- Rounding is half-up in integer arithmetic. For the number of branches of a product:
  `count = max(1, (2 * share_permille * n_branches + 1000) // 2000)`. Python's `round()` (banker's
  rounding) is not used.
- Explicit ordering everywhere (sorted lists, no iteration over sets); decimal values use
  `decimal.Decimal`, not `float`.
- CSV is written as UTF-8 with `\n` line endings and a fixed column order, on every platform.
- The system clock is never read. Time comes from the configuration (`period_start`, `period_end`,
  `reference_time`) and `Africa/Cairo` is used by name (Django's `TIME_ZONE` stays `UTC`).
- Timestamps in CSV are UTC ISO 8601 with a `Z` suffix (proposal).

### 4.3 Output layout (file names are proposals; the CSV, per-branch ledger and manifest are approved)

```
chains.csv  branches.csv  ingredients.csv  products.csv  product_ingredients.csv
suppliers.csv  product_suppliers.csv  assortment.csv
branch_reporting_days.csv  inventory_snapshots.csv
transactions/<chain>/<branch>.csv        sale, return, receipt, adjustment rows
data_quality_issues.csv  data_quality_report.json
ground_truth/                            sidecar, see 4.6
manifest.json
```

Entities use stable string business keys (for example `chain-01`, `branch-01-07`). The choice between
UUID and bigint primary keys stays a P4 decision; the P4 loader maps the keys. Each transaction row also
carries the `business_date` (derived from `occurred_at`) so that validators and the DST tests can use it
(proposal; P4 decides what the permanent ledger stores).

### 4.4 Golden manifest and golden testing

- A golden manifest is stored in the repository (proposed path
  `backend/tests/datagen/golden/fixture_manifest.json`). It holds the expected values for the fixture
  profile: the file list, the row count of each file and the **SHA-256 of each file**.
- The test generates the fixture into a temporary directory and compares the result with the **stored
  expected SHA-256 values**. Comparing two files generated in the same run is not enough and is not the
  test. The same stored values must pass on Windows (development) and on Linux (CI).
- The manifest, and `manifest.json` written by the generator, must not contain timestamps that vary,
  absolute paths, host names, usernames or any other non-deterministic metadata. Paths are relative with
  `/` separators. They contain the schema version, profile name, seed, a digest of the canonical
  configuration, the period, and the file entries.
- A change in generator behaviour changes the digests. Updating the golden manifest is a deliberate step
  in the same PR, reviewed with the reason for the change.

### 4.5 Late reporting

- `business_date` is the date on which the sales or returns happened. It is derived from `occurred_at`
  (the 12:00 `Africa/Cairo` anchor) and never changes.
- `first_received_at` is when the report actually reached the system.
- A late report keeps its `business_date` and `occurred_at`; only the receipt time moves. It makes the
  day "known" later, which P5 needs to test `as_of` evaluation: before `first_received_at` the system
  did not yet know that business day.
- Initial default (approved): 3% of reported branch-days arrive 1 to 3 days after the end of the
  business day, uniformly. The other reports arrive shortly after the end of the business day (the
  exact time is an implementation detail). Both values are configurable. A late report is normal data,
  not a defect, and it is not counted in the data-quality report.
- The `recorded_at` of every `sale` and `return` row of a business day equals the receipt time of that
  day's report, and is always after the end of that business day (R2). The reporting day is the sales
  report of ADR-0009 (with returns, ADR-0011); `receipt` and `adjustment` rows are not part of it. They
  have their own `recorded_at`, after the end of their business day, and do not depend on the day's
  reporting row.
- A branch that stops reporting (defect) is silent: no `branch_reporting_day`, no `sale`, `return`,
  `receipt` or `adjustment` rows and no snapshot update after its stop date. Its snapshot keeps the
  `as_of` of its last report, and what really happened goes to the ground truth.
- Rows with a `recorded_at` after `reference_time` are not written (R3); they go to the ground truth as
  "not yet received". `reference_time` must be at least the end of `period_end` plus a margin for normal
  arrival, so that normal reports of the last day are received. Its default is a configuration detail
  to be set in batch A.
- A late day counts as reported (ADR-0009 and Q23: zero, sales or returns, with net demand as in
  ADR-0011) once received; the generator does not move such a day into the "not reported" case.
- This plan generates one submission per reported branch-day (`submission_count = 1`). Resubmissions and
  corrections are not part of this plan and would need a separate approval.
- ADR-0009 is not changed; the plan only sets values the ADR left open.

### 4.6 Ground-truth sidecar

Approved earlier (ADR-0011): lost demand is stored in a separate ground-truth sidecar, not in the ledger.
Proposal for batch C (needs explicit approval, because ADR-0011 left the sidecar's other content
undecided): the sidecar also holds the sales rows withheld by the zero-sales-gap defect and the clean
values behind each injected defect, so that detectors can be checked against the truth. It also holds
the rows that were not yet received at `reference_time` (R3). The sidecar is never loaded into a
database by P2. **Status (2026-11-20): the owner approved this proposal for batch C; see ADR-0012,
decision 6.** Detectors that use the ground truth (the zero-sales gap detector) are **test oracles**:
they check the injector, and are not detection rules for the system, which has no ground truth in P5 or
P7.

### 4.7 Catalog (approved decision 10; counts are approximate)

- About 300 ingredients (global reference) in the demo profile, and a smaller number in the fixture
  profile (R4); about 10% compound products (several ingredients).
- Products are per chain (Q4), with structured fields: dosage form and route from controlled lists,
  strength value and unit per ingredient. Product and ingredient names are generated from syllables;
  they are not real drug names or real active-substance names (R5). Chain, branch and supplier names
  are synthetic too: generated, not the names of real organizations (owner, 2026-11-20).
- Structured groups: several products of a chain share the same ingredient set, strength, dosage form and
  route, so that P6 (Q6 matching rule) has alternatives to find. The group sizes are configuration.
- **Strength units.** Strength values are `decimal.Decimal` with a controlled unit list (for example
  `mcg`, `mg`, `g` for mass and `ml` for volume). Equivalent values are the same value after
  normalization to a base unit: `500 mg` and `0.5 g` are equal, and are **not** a defect. Detectors and
  tests compare normalized values, never the spelling of the unit.

### 4.8 Assortment and the fixture size

Rule (A3, approved): for each tier, a product is available in `max(1, round_half_up(share x branches))`
branches of its chain, chosen by seed; every product is therefore in at least one branch. Tier sizes of
the product list are 20% / 50% / 30%, with branch shares 100% / 60% / 20%. The minimum of 1 applies to
the number of branches only; the number of products of each tier is allocated from the product list by
the largest-remainder method, with no minimum, so that the tiers add up to the product count.

**Fixture profile** (2026-04-01 through 2026-04-30; 2 chains x 3 branches x 40 products per chain):

| Tier | Products (share of 40) | Branches per product | Pairs |
|---|---|---|---|
| Core | 8 (20%) | 3 (100% of 3) | 8 x 3 = 24 |
| Regular | 20 (50%) | 2 (60% of 3 = 1.8, rounded half up) | 20 x 2 = 40 |
| Tail | 12 (30%) | 1 (20% of 3 = 0.6, rounded to 1, minimum 1) | 12 x 1 = 12 |
| **Per chain** | 40 | | **76** |
| **Two chains** | 80 | | **152** |

This replaces the earlier figure of about 130 pairs. That figure applied the expected share of 56%
(20% x 100% + 50% x 60% + 30% x 20%) to the 240 possible pairs (2 chains x 3 branches x 40 products),
which gives about 134, and it ignored rounding. With only three branches, rounding 1.8 up to 2 and
0.6 up to 1 raises the real share to 76 of 120 possible pairs per chain (63%). The fixture size itself
(2 chains, 3 branches, 40 products per chain, 30 days) is unchanged.

**Demo profile** (2026-05-01 through 2026-10-31; 3 chains; 10 to 30 branches per chain; 2,000 products
per chain, Q9). Pairs per chain = 400 x B + 1,000 x round_half_up(0.6 B) + 600 x max(1,
round_half_up(0.2 B)). For example B = 10 gives 11,200, B = 20 gives 22,400, B = 30 gives 33,600; three
chains of 20 branches give about 67,000 pairs. These are calculated, not measured.

## 5. Initial simulation defaults (approved as configurable synthetic defaults, not business rules)

| Parameter | Initial default |
|---|---|
| Probability of a sale on a day (core / regular / tail) | 0.30 / 0.17 / 0.05 |
| Units on a sale day (mean, core / regular / tail) | 4 / 2.5 / 1.5 |
| Return probability | 2% of sale days |
| Return lag and quantity limit | 0 to 14 days. Each returned unit must be linked to a sale from the same branch-product pair within the preceding 14 days. |
| Restockable share of returns | 0.70 (ADR-0011 decision 9) |
| Replenishment review interval | 14 to 28 days, random per pair |
| Lead time | `product_suppliers` value, else 2 to 10 days |
| Order-up-to coverage | 10 to 35 days of the pair's average demand |
| Probability that an order is missed | 10% |
| Opening stock | 5 to 40 days of average demand |
| Late reports | 3% of reported branch-days, 1 to 3 days late (section 4.5) |

The replenishment logic is the generator's own and is deliberately imperfect. It must not use the
system's replenishment or coverage logic, so that it does not produce idealized data that hides
stockouts (ADR-0011). Event order within a business date (opening adjustment, receipts, sales capped by
stock, then returns; restockable returns available from the next day) is an implementation detail.

## 6. Defects (12 types; rates are initial configurable defaults, not business rules)

No new defect types are added and no rate is changed by this plan.

| Defect | Injection | Detector | Initial rate |
|---|---|---|---|
| Missing `as_of` | `as_of` empty on a snapshot | value is empty | 1% of snapshots |
| Very old `as_of` | `as_of` older than a configurable "very old" limit (not the Q5/Q22 policy) | age above the limit | 2% of snapshots |
| Negative quantity | negative snapshot quantity | quantity below 0 | 0.5% of snapshots |
| Duplicate transactions | repeated `external_ref` or an identical row | repeated key or row | 0.2% of ledger rows |
| Future dates | `occurred_at` after `reference_time` | date after `reference_time` | 0.1% |
| Unknown product codes | product code not in the catalog | key not found | 0.1% |
| Sales without a reporting record | the reporting row is removed from a branch-day that has sales and no returns (R1) | sale or return without `branch_reporting_day` | 0.5% of branch-days with sales |
| Branch stops reporting | the branch goes silent after a stop date (section 4.5) | no report for N consecutive days before `reference_time` (N configurable and larger than the maximum report delay, so that late reports are not flagged); the stop date itself is known only to the ground truth | about one branch per chain |
| Spikes / outliers | units multiplied by a large factor | far above the pair's average | 0.1% of sale rows |
| Zero-sales long gaps | a pair's sales withheld over a long window while the branch reports | see below | 1% of pairs |
| Missing lead time | `lead_time_days` empty | value is empty | 10% of `product_suppliers` |
| Inconsistent strength units | a unit changed without converting the value (the real strength changes) | normalized strength differs from the catalog truth (section 4.7) | 1% of products |

Rules that apply to all of them:

- **Order:** the clean data is generated first, the clean invariants are tested on it (section 7), and
  only then are defects injected.
- **Returns:** returns without a reporting record are **not** injected (ADR-0011, clarified 2026-11-20).
  The validation only detects that inconsistency, for a sale or a return. The injection of "sales
  without a reporting record" never touches a branch-day that has returns (R1), and a test checks that
  after injection no return is left without a reporting record.
- **Zero-sales long gaps** are judged against the ground truth. A long run of zero sales is not an error
  by itself (a tail product can sell rarely). A gap is a defect only if the ground truth shows that the
  pair sold units in the window and the observed data does not. Stockouts are not flagged: the truth
  records the units actually sold, which are limited by stock, and lost demand is separate.
- **Strength units:** `500 mg` against `0.5 g` is not a defect. The detector compares normalized values.
- **No false positives:** every detector must report nothing on the clean data.
- The data-quality issues stream carries the issue type and `branch_id`, `business_date` and, where
  relevant, the product, as in ADR-0009 decision 8. Where defects are stored permanently is a P4
  decision.
- **One defect, one primary issue.** Each injected defect has one primary issue. A few defects also make
  a validator raise a secondary issue, which the test expects explicitly instead of counting it as a
  false positive: a **future date** falls on a day with no reporting row, so it is also a transaction
  without a reporting record; an **unknown product code** is not in the branch assortment, so it is also
  reported as a transaction outside the assortment (ADR-0011 decision 10). Batch C fixes the complete
  list, and the test compares the detected issues with the primary issues plus the listed secondary ones.

## 7. Batches

### Batch A - foundation and reference data
- Configuration, profiles (fixture, demo, scale) and validation (inclusive period, tier shares).
- RNG utilities and the AST allowlist test.
- The golden manifest starts here, with the catalog and assortment files of the fixture, and grows with
  each batch, so that a Windows and Linux difference shows up in the first PR and not in the last.
- A test that `ZoneInfo("Africa/Cairo")` loads (decision 8: run on Linux CI first). If it fails there,
  work stops and a separate approval is asked for `tzdata` or another solution.
- Chains, branches (10 to 30 per chain), ingredients, products and structured groups, suppliers and
  `product_suppliers`, tiers and the assortment, CSV writers.
- Tests: determinism, tier counts and branch counts, at least one branch per product, validation errors,
  the stdlib-only rule. All database-free.

### Batch B - simulation and reporting
- Daily simulation per assortment pair: opening `adjustment`, receipts, sales capped by stock (partial
  sales allowed), returns with `returned_units` and `restocked_units`, lost demand to the sidecar.
- Branch reporting days, `occurred_at` at 12:00 `Africa/Cairo`, `recorded_at`, late reports (section
  4.5),
  snapshots, streaming per branch.
- Tests (clean data): the stock equation for every pair, no negative stock, sold at most available,
  returns at most sales, `business_date` correct on 2026-04-24 and 2026-10-29, the fixture contains a
  stockout and a low-cover case, output does not depend on chunk size, late-report share and delay,
  `recorded_at` after the end of the business day (the report receipt time for `sale` and `return`, an
  independent time for `receipt` and `adjustment`), rows after `reference_time` withheld to the ground
  truth, a silent branch has no rows of any type after its stop date. The golden manifest grows with the
  ledger, reporting days and snapshots.

### Batch C - defects and report
- The 12 defect types with configurable rates, detectors, the data-quality issues stream, the
  data-quality
  report and the ground-truth content of section 4.6.
- Tests: every defect present at its configured rate, found by its detector, none found on clean data,
  returns never injected, no return left without a reporting record after injection, equivalent strength
  units not flagged, gaps judged against the truth, the detected issues equal the primary issues plus
  the listed secondary ones. The golden manifest grows with the defect outputs.

### Batch D - command and packaging
- The management command, demo profile, manifests, the small scale-profile check, the completed golden
  manifest and its test (section 4.4), a README section, and a measured run time and memory for the
  demo profile (replacing the estimates).
- The golden test must pass on Linux CI with the values produced on Windows.

## 8. Acceptance criteria for P2

The criteria of `docs/IMPLEMENTATION_ROADMAP.md` (P2) and ADR-0011 apply. In addition:

1. Output equals the stored expected SHA-256 values on Windows and on Linux CI, from batch A on.
2. The manifests contain no varying timestamps, absolute paths or other non-deterministic metadata.
3. The fixture has 152 pairs (76 per chain) and the counts of section 4.8.
4. A late report keeps its `business_date`; its `first_received_at` is 1 to 3 days after the end of
   the day.
5. Normalized strengths are used by the strength-unit detector and tests.
6. Every detector finds nothing on clean data; clean invariants pass before injection.
7. After injection no return is left without a reporting record, and no row is written after
   `reference_time` (it goes to the ground truth).
8. No new dependency is added; all tests are database-free.

## 9. Risks and estimates

The statements in this section are historical planning notes, written before the implementation. The
actual verification results are in section 10 (status of the open items) and section 11 (implementation
results), and in [ADR-0012](../adr/0012-p2-implementation-decisions.md).

- **Cross-platform determinism** is the main risk. Mitigation: integer arithmetic, `random()` only,
  explicit ordering, and the stored golden values checked on Linux CI.
- **Time zone database.** `tzdata` is installed only on Windows in `uv.lock`; Linux availability is
  checked by the batch A test (decision 8). Not verified yet.
- **Run time of the demo profile** is not measured; the calculated size is about 3 million ledger rows.
  Batch D measures it.
- **Batch B is the largest.** If it grows too large, it can be split; that needs the owner's approval.
- **Catalog scope creep** (P6 needs): keep the catalog structured and bounded.
- Effort (an estimate, not a commitment): A about 1 day, B about 1.5 to 2 days, C about 1 to 1.5 days,
  D about 1 day, plus review, PR and CI for each batch.

## 10. Still open or needing separate approval

- Batch A itself (explicit go-ahead).
- Adding `tzdata` or any dependency, if the Linux test fails.
- The extra content of the ground-truth sidecar (section 4.6).
- Resubmissions and corrections (section 4.5), and any change to the defect list or rates.
- File and module names, the UTC `Z` timestamp format and the extra `business_date` column (proposals).
- The exact fixture ingredient count (about 30) and the default of `reference_time` (batch A
  configuration,
  reviewed in that PR).
- P4 and P5 items stay as in ADR-0011 (return condition and assortment storage; negative net demand and
  stockout-censored demand; the Q8 window).

### Status of these items after the implementation (2026-11-20)

- Batch A approval: batch A was implemented and merged as PR #18.
- `tzdata` or another dependency: not needed. `ZoneInfo("Africa/Cairo")` loads on the Linux CI job
  (`tests/datagen/test_timezone.py`), and `pyproject.toml` and `uv.lock` have not changed since the P1
  skeleton commit. The Docker image was not checked.
- Extra content of the ground-truth sidecar: decided, ADR-0012 decision 6.
- Resubmissions and corrections, and any change to the defect list or rates: not done; no defect type was
  added and no rate of section 6 changed.
- File and module names, the UTC `Z` timestamp format and the `business_date` column: implemented as
  proposed, except that the module layout differs in places (section 11.3). What is stored permanently
  stays a P4 decision.
- Docker image and `Africa/Cairo`: not verified in P2; assigned to P3 as an environment/runtime
  verification item (owner, 2026-11-20).
- Cross-platform verification of the demo profile: not done in P2 (the golden test covers the fixture
  profile only); assigned to P5 (owner, 2026-11-20).
- Loading the ground-truth sidecar into a database: open and undecided; no target phase.
- Fixture ingredient count and the default of `reference_time`: implemented as 30 ingredients and the end
  of `period_end` plus 5 days (`REFERENCE_MARGIN_DAYS` in `config.py`).
- P4 and P5 items: unchanged.
- New, open for P5 by owner decision (ADR-0012, decision 14): seasonality and trend in the synthetic
  demand. The P2 simulation has neither.

## 11. Implementation results

### 11.1 Batches and pull requests

| Batch | Pull request | Merge commit |
|---|---|---|
| A - foundation and reference data | #18 | `014877d` |
| B - simulation and reporting | #19 | `15d26a7` |
| C - defects and report | #20 | `8694077` |
| D - command and packaging | #21 | `37278fe` |
| Acceptance tests (Q23 cases, return linkage) | #22 | `7d0d07b` |

Each pull request passed the `backend` job of CI (`ruff check`, `ruff format --check`,
`manage.py check` and the whole test suite against a PostgreSQL service, on `ubuntu-latest` with
Python 3.14). That job does not build the Docker image.

### 11.2 Evidence for the acceptance criteria of section 8

| # | Criterion | Evidence |
|---|---|---|
| 1 | Output equals the stored SHA-256 values on Windows and on Linux CI | `tests/datagen/test_golden.py::test_output_equals_the_stored_golden_manifest` and `::test_every_listed_file_hashes_to_its_stored_sha256`. The stored values were produced on the Windows development machine; the CI job ran these tests in pull requests #18 to #22 and passed. This covers the fixture profile only, not the demo profile. |
| 2 | No varying timestamps, absolute paths or other non-deterministic metadata in the manifests | `tests/datagen/test_golden.py::test_manifest_has_no_varying_or_machine_specific_metadata` |
| 3 | The fixture has 152 pairs (76 per chain) and the counts of section 4.8 | `tests/datagen/test_assortment.py::test_fixture_has_152_pairs_76_per_chain_with_the_documented_tiers` |
| 4 | A late report keeps its `business_date`; `first_received_at` is 1 to 3 days after the end of the day | `tests/datagen/test_reporting.py::test_late_reports_keep_their_business_date_and_arrive_one_to_three_days_after_the_day` |
| 5 | Normalized strengths are used by the strength-unit detector and the tests | `tests/datagen/test_defects.py::test_equivalent_strength_units_are_not_flagged_and_a_unit_change_is` and `tests/datagen/test_catalog.py::test_strength_units_are_controlled_and_equivalent_spellings_normalize_equal` |
| 6 | Every detector finds nothing on clean data; the clean invariants pass before injection | `tests/datagen/test_defects.py::test_no_detector_finds_anything_on_clean_data` (three seeds) and `::test_no_detector_finds_anything_on_clean_data_of_a_bigger_dataset`; the clean invariants are tested in `tests/datagen/test_simulation.py` (for example `test_stock_equation_holds_for_every_pair`); the injector only reads the clean files |
| 7 | After injection no return is left without a reporting record, and no row is written after `reference_time` | `tests/datagen/test_defects.py::test_returns_are_never_injected_and_no_return_is_left_without_a_reporting_record`, `::test_nothing_is_recorded_after_reference_time_even_when_it_is_close_to_the_last_report` and `tests/datagen/test_reporting.py::test_rows_recorded_after_the_reference_time_are_withheld_to_the_ground_truth` |
| 8 | No new dependency; all tests are database-free | `pyproject.toml` and `uv.lock` have no commit after the P1 skeleton commit `da51be7`. No test in `tests/datagen` uses the `django_db` mark, so pytest-django blocks database access in them, and they passed locally with an unreachable `DATABASE_URL`. CI has a PostgreSQL service, so CI alone does not show that these tests are database-free. |

Pull request #22 added two tests: the one that tells apart a reported day without sales, a day without a
report and sales without a reporting record,
`tests/datagen/test_defects.py::test_a_reported_zero_sales_day_a_day_without_a_report_and_sales_without_a_report_differ`,
and the one for the return rule of section 5,
`tests/datagen/test_simulation.py::test_every_returned_unit_traces_to_a_sale_of_the_pair_within_the_lag_limit`.

### 11.3 Differences from the plan as written

- **Return rule (section 5):** the wording was changed by the owner (ADR-0012, decision 13). The original
  wording was "total returns of a pair at most its sales of the last 14 days". The implementation links
  each returned unit to a sale of the same pair; it does not enforce an aggregate cap over a 14-day
  window.
- **Modules (section 4.1):** the layout differs from the proposal. The detectors are in `quality.py`, and
  `defects.py` holds the injector; `units.py`, `branch.py` and `csvio.py` were added. The command is at
  `apps/datagen/management/commands/generate_synthetic_data.py`, as proposed.
- **Golden manifest (section 4.4 and batch D):** no new golden file was added in batch D. The fixture's
  `fixture_manifest.json` lists the clean files and the defect outputs; its `files` entry for
  `data_quality_report.json` uses the number of issues as `rows`.
- **Seasonality and trend:** not implemented; open for P5 (ADR-0012, decision 14).
- **Measurements:** the run time and the memory of the demo profile are in ADR-0012 ("Observed
  implementation behavior") and in the README, with their limits; they replace the estimate of section 9.
