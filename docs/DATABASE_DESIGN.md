# DATABASE_DESIGN — Pharmacy Inventory Intelligence System

Status: APPROVED as the P1 baseline design (P1 sign-off by the owner, 2026-11-20). Items marked proposal, assumption or OPEN, and table and field names, stay proposals until decided (P4 decides the schema); open questions stay recorded in OPEN_QUESTIONS.md. `accounts.0001_initial` has been generated. Its PostgreSQL constraint tests passed on PostgreSQL 17 in disposable CI infrastructure (first in GitHub Actions run 44167125574, commit 2368dee, with 16 tests; the suite now has 17 and runs on every pull request). Migrations have been applied only to disposable databases: the CI PostgreSQL service and, on 2026-11-18, the local Docker Compose database (README); the constraint tests were not run on the compose database. Nothing has been applied to a shared, Supabase or production database, and nothing was tested on other PostgreSQL versions or locale/collation configurations; no other migrations exist. The P4 schema shape was decided on 2026-12-11 in [ADR-0016](adr/0016-database-environments-roles-and-tenant-context.md) and [ADR-0017](adr/0017-p4-schema-shape-and-deferrals.md); this document is aligned with those decisions, but P4 is not implemented and the table/field names below are still proposals until their migrations exist.
Convention: every tenant-owned table has `chain_id` (FK → chain), `created_at`, `updated_at`. Tenant tables use `UUIDField` primary keys; `User` keeps `bigint` (ADR-0004, ADR-0017 a). Public API identifiers are the P2 business codes, not the UUIDs. All timestamps `timestamptz` in UTC.

---

## 1. Entity-Relationship Overview

```
Chain 1───* Branch
Branch 1───* BranchReportingDay                       (one per business date; Q23, ADR-0009)
User ───* Membership(role, branch?) ───* Chain   [Q17 decided: option (c); Membership implemented in P4]
Chain 1───* Product *───* ActiveIngredient   (via ProductIngredient)
Chain 1───* Supplier ───* ProductSupplier *─── Product
Branch 1───* InventorySnapshot *─── 1 Product         (latest known stock)
Branch 1───* InventoryTransaction *─── 1 Product      (append-only ledger)
Branch+Product 1───* ForecastResult                   (derived)
Product 1───* AlternativeSuggestion *─── 1 Product    (source → candidate)
Branch+Product 1───* Alert
(future) Product 1───* Batch(expiry) ─── InventoryTransaction.batch_id
```

---

## 2. Tables

### chain  (the tenant)
| Field | Notes |
|---|---|
| id | UUID PK (internal) |
| code | P2 `chain_id` (`chain-01`), unique; the public identifier |
| name | unique |
| is_active | soft-disable a tenant |
| settings (jsonb) | threshold defaults: freshness hours (Q5, accepted 2026-11-19 in ADR-0007; the 24–72h status is Q22, decided 2026-11-20 in ADR-0013), target cover days (Q7, accepted in ADR-0007), safety days — **safety stock is still OPEN (Q7)** |

### branch
| Field | Notes |
|---|---|
| id, chain_id | UUID PK; FK chain |
| code | P2 `branch_id` (`branch-01-01`), unique per chain; the public identifier |
| name, city/region | free text |
| is_active | |
Constraints: `UNIQUE(chain_id, code)`; `UNIQUE(chain_id, id)` so composite FKs can prove that a child row and its branch share a chain.

### user / membership
- `user`: id (bigint), email (system-wide case-insensitive unique via `Lower(email)`; `CHECK` non-empty, lower-case and printable-ASCII-only — prototype policy, see `docs/design/ACCOUNTS_USER.md`), full_name, password hash, is_active, is_staff, date_joined. **No tenant fields** (Q17 decided: option (c); see `docs/design/ACCOUNTS_USER.md`).
- `membership`: id (UUID), user_id (bigint), chain_id, branch_id, role (`chain_admin|purchasing_manager|branch_manager|pharmacist|analyst`), is_active, created_at, updated_at.
  `UNIQUE(user_id, chain_id, branch_id, role)` with `nulls_distinct=False`, so one user may hold several roles in the same branch (for example `branch_manager` and `pharmacist`). Database `CHECK`s enforce the role allow-list and the branch scope (ADR-0017 f): `branch_id` is **null** for `chain_admin`, `purchasing_manager` and `analyst` (chain-wide), and **non-null** for `branch_manager` and `pharmacist` (ADR-0014). A composite FK `(chain_id, branch_id)` → `branch(chain_id, id)` rejects a branch from another chain. Re-adding a role that exists as an inactive membership reactivates that row; it never creates a duplicate. Authorization is evaluated per membership as a `(role, scope)` pair: an action on a branch is allowed only if a single active membership grants it on that branch (or chain-wide, for chain-level roles), and permissions and scopes from different memberships are never combined. One active chain per user is a service-level MVP rule (Q3, ADR-0007) plus a test; a partial unique index cannot express it without a trigger. Nobody may create, change or deactivate their own memberships, and the last active `chain_admin` of a chain cannot be deactivated or demoted; break-glass lets the platform admin replace a `chain_admin` only when no active `chain_admin` (with an active user) exists, with the platform admin as the audited actor (ADR-0014). Membership changes lock the chain row with `SELECT ... FOR UPDATE`; the last-admin and break-glass races are tested (ADR-0017 f).
Role set decided (Q2, ADR-0007); membership shape and permission matrix decided in [ADR-0014](adr/0014-permission-matrix-and-membership-rules.md). Platform admin is a Django staff flag, not a tenant role, and never bypasses tenant resolution. Users are deactivated, never deleted, so the audit trail keeps its actor references. RLS on `membership` uses the tenant policy `chain_id = app.current_chain` for all commands plus a `FOR SELECT`-only self policy `USING (user_id = app.current_user)` for login and membership resolution; because it is `FOR SELECT`, its `USING` is never reused as a `WITH CHECK`, so membership writes are governed only by the tenant policy (ADR-0016 d).

### active_ingredient
| Field | Notes |
|---|---|
| id, name (normalized), code (optional, e.g. ATC) | Global read-only reference; products reference it (Q4, decided 2026-11-19, ADR-0007). |

### product
| Field | Notes |
|---|---|
| id, chain_id | UUID PK; FK chain |
| code / sku | P2 `product_id` (`prod-01-0001`); `UNIQUE(chain_id, code)`; the public identifier |
| name (brand), manufacturer | |
| dosage_form | tablet, syrup, … (controlled list) |
| strength_value + strength_unit | structured, **not** free text — needed for matching |
| route | oral, topical, … |
| pack_size | informational only in MVP |
| is_active, requires_prescription (bool) | rx flag informational — Q |
| status | `active|discontinued` |

### product_ingredient
`product_id, ingredient_id, strength_value, strength_unit` — supports combination drugs. `PK(product_id, ingredient_id)`.

### supplier / product_supplier  (optional for MVP, needed for lead time)
- `supplier`: id (UUID), chain_id, code = P2 `supplier_id` (`sup-01-01`), name; `UNIQUE(chain_id, code)`.
- `product_supplier`: product_id, supplier_id, `lead_time_days` (nullable), `min_order_qty` (nullable), `is_preferred`.
Lead time is **missing-able** by design (data-quality defect scenario).

### inventory_snapshot  (latest known state — what the UI shows as "stock")
| Field | Notes |
|---|---|
| id, chain_id, branch_id, product_id | `UNIQUE(branch_id, product_id)` |
| quantity | integer; may be negative in bad data (flagged, not corrected) |
| as_of | **when the quantity was true/observed** (nullable ⇒ `unknown`) |
| received_at | when the system got it |
| source | `synthetic|manual|import|derived` |
| freshness_status | `fresh|stale|unknown` — materialized by service from `as_of` and chain threshold; recomputable |
| quality_flags (text[]/jsonb) | `negative_qty`, `missing_timestamp`, `duplicate`, … |
Rule: a UI/API consumer must treat only `fresh` as confirmed stock. `as_of` measures stock freshness only; it is not a sales report (see `branch_reporting_day`).

### inventory_transaction  (append-only ledger)
| Field | Notes |
|---|---|
| id, chain_id, branch_id, product_id | |
| type | `sale|receipt|adjustment|transfer_in|transfer_out|return|write_off` |
| quantity_delta | signed |
| occurred_at | business time (nullable/invalid in defect cases). In P2 daily aggregated records it is the 12:00 `Africa/Cairo` anchor of the business date, not the actual transaction time (ADR-0011) |
| recorded_at | system time. In P2 data it is after the end of the reported business day (ADR-0011) |
| external_ref | idempotency / dedup key (`UNIQUE(chain_id, external_ref)` where not null). A duplicate P2 `external_ref` is recorded as a `data_quality_issue`, not inserted twice. |
| returned_units | nullable; return rows only; `>= 0` and `>= restocked_units` |
| restocked_units | nullable; return rows only; `>= 0`; the stock effect of a return |
| batch_id | **nullable, reserved for future batch tracking** |
CHECK (ADR-0017 b): a `return` row has both return columns non-null, `0 <= restocked_units <= returned_units`, and `quantity_delta = restocked_units`; every other `type` has both columns null. No UPDATE/DELETE in application code; corrections = new rows.
Indexes: `(chain_id, branch_id, product_id, occurred_at)`.

### P2 generated data: returns, stock simulation and assortment  (ADR-0011)
Logical output of the P2 generator. **These are not new tables**; permanent storage is decided in P4.
- **Returns.** A P2 `return` record carries `returned_units` and `restocked_units`, with
  `0 <= restocked_units <= returned_units`. `restocked_units` go back into available stock; the rest
  (`returned_units - restocked_units`) are non-restockable and do not increase stock. "Restockable" is
  used for returns; "sellable unit" (Q13, Q24) names the unit of measure and is a different concept.
- **Stock and demand are separate.**
  `EndingStock = OpeningStock + Receipts + RestockedUnits - SoldUnits`.
  `NetDemand (branch, product, business date) = SoldUnits - ReturnedUnits`, counting all returned units,
  restockable or not (Q12). The first is the inventory effect, the second is the demand signal.
- **Opening stock.** One `adjustment` transaction per assortment pair at `period_start`, so that the
  snapshot reconciles with the ledger.
- **Stockouts.** Observed sales never exceed available stock; partial sales are allowed. Lost demand is
  **not** a ledger row: it is kept in a separate ground-truth sidecar.
- **Assortment.** Logical output with `chain_id`, `branch_id`, `product_id` and `tier`
  (core 20% / regular 50% / tail 30% of products, available in 100% / 60% / 20% of branches; every
  product in at least one branch; deterministic by seed). Fixed for the whole period. A missing row
  means "not carried"; it never means "no data". P4 stores only the current period in the
  `assortment` table above (ADR-0017 d).
- **Representation of the return condition in the permanent ledger.** Decided in
  [ADR-0017](adr/0017-p4-schema-shape-and-deferrals.md): `inventory_transaction` adds nullable
  `returned_units` and `restocked_units`; a return row carries both, `0 <= restocked_units <=
  returned_units`, and `quantity_delta = restocked_units`; every other type carries neither column.

### assortment  (P4; ADR-0017 d)
| Field | Notes |
|---|---|
| id, chain_id, branch_id, product_id | UUID keys; `chain_id` is direct so RLS is `chain_id = app.current_chain` |
| tier | `core|regular|tail` (P2 values) |

`UNIQUE(chain_id, branch_id, product_id)`. Composite FKs `(chain_id, branch_id)` and
`(chain_id, product_id)` reject a cross-chain pair. Only the **current** assortment is stored; P2
fixes it for the period and P5 treats a missing row as "not carried". There are no
`valid_from`/`valid_to` columns in P4.

### data_quality_issue  (P4; ADR-0017 c)
| Field | Notes |
|---|---|
| id | UUID PK |
| chain_id | tenant key; set by the loader |
| issue_type | P2 `issue_type` (the loader validates it against the generator's set) |
| branch_code | P2 `branch_id`; nullable; empty normalizes to NULL |
| business_date | nullable; empty normalizes to NULL |
| product_code | P2 `product_id`; nullable, and an unknown code is allowed because it is the defect |
| detail | P2 `detail` text; not renamed to `details` |
| external_ref | optional link to a ledger row; **not** a mandatory FK |
| created_at | load time |

`UNIQUE(chain_id, issue_type, branch_code, business_date, product_code)` with
`NULLS NOT DISTINCT`, so empty fields dedupe. The codes are not foreign keys: a P2 issue may name an
unknown product or an empty value. There is no mandatory `transaction_id`; a duplicate P2
transaction is recorded as an issue instead.

### branch_reporting_day  (Q23, decided 2026-11-19, [ADR-0009](adr/0009-branch-reporting-day.md))
Records that a branch **submitted its sales data for one business date**: one row per branch per date.
Field names and the `source` values are suggestions that follow the conventions of this document.

| Field | Notes |
|---|---|
| id | UUID PK (ADR-0017 a) |
| chain_id | Required, following the tenant-owned-table convention; must equal `branch.chain_id` (composite FK) |
| branch_id | FK branch |
| business_date | The date the sales data is for. Computed in one fixed prototype timezone, `Africa/Cairo` |
| first_received_at | When the first submission for that date arrived |
| last_received_at | When the latest submission for that date arrived |
| submission_count | Number of submissions received for that date (at least 1) |
| source | Proposal: `synthetic|manual|import`, as on `inventory_snapshot` |
Constraint: `UNIQUE(branch_id, business_date)`.

Meaning of the three cases for a branch, a product and a date:
| Case | `branch_reporting_day` row | `sale` transactions | Demand for that day |
|---|---|---|---|
| Reported, no sales | exists | none | **zero** when there is also no return that day; a day with only returns has negative net demand (handled in P5, ADR-0011) |
| Reported, with sales | exists | one or more | net demand: sold units minus returned units (Q12, ADR-0011) |
| Not reported | **missing** | none (a sale or return here is a data-quality inconsistency, see below) | **unknown**, excluded from averages |

Rules (owner decisions 2026-11-19):
- **Reporting is a sales report.** An `inventory_snapshot` alone does not count. `as_of` measures stock
  freshness (Q5, Q22) and is separate from sales-reporting completeness.
- **Branch level in the MVP.** A date is complete or missing for the branch as a whole. Partial
  per-product reporting is out of scope.
- **Sales and returns without a reporting row** are a data-quality inconsistency: flag it and exclude that
  day from demand-average calculations. The original `sale` and `return` transactions are kept and never
  deleted because of it. Returns are part of the daily sales reporting scope (ADR-0011).
- **Late reports and corrections are accepted.** `first_received_at` and `last_received_at` are kept and
  `submission_count` is maintained, so that what was known at a given timestamp can be evaluated where
  applicable (for example, `first_received_at` shows whether a date was already reported at that time).
- **One fixed timezone, `Africa/Cairo`,** for the prototype; no per-chain or per-branch timezone setting in this phase.
- **Implementation note (DST).** `Africa/Cairo` observes daylight-saving time. `business_date` and the daily aggregation of data must use timezone-aware date boundaries, and must not assume that every day is 24 hours long.

Quality flag for a sale without a reporting row (owner, 2026-11-19): it is **not** stored on `inventory_snapshot`,
because the problem concerns sales and reporting, not stock. It is stored in `data_quality_issue` (above) with the
P2 identity `(issue_type, branch_code, business_date, product_code)`; the reporting day is implied by the date and
is not a mandatory FK, because the defect may exist precisely when the reporting row is missing (ADR-0017 c).

Still OPEN, not decided here: how the 28-day window of Q8 counts days (calendar days or reported days) and the
minimum number of reported days needed for confidence (both for P5).

### forecast_result  (derived, reproducible)
| Field | Notes |
|---|---|
| id, chain_id, branch_id, product_id | |
| computed_at | |
| window_start, window_end | input window of transactions |
| avg_daily_consumption | |
| stock_used, stock_as_of, stock_freshness | stock value used and its trust level |
| days_of_cover | nullable if consumption 0/unknown |
| risk_level | `ok|watch|at_risk|critical|unknown` |
| suggested_reorder_qty | nullable |
| confidence | `high|medium|low` (low when stale/sparse data) |
| method, parameters (jsonb) | e.g. `moving_average`, window days — for reproducibility |
| explanation (jsonb) | human-readable inputs/reasoning |
Keep latest per branch-product plus history (can be pruned later).

### alternative_suggestion
| Field | Notes |
|---|---|
| id, chain_id | |
| source_product_id, candidate_product_id | |
| match_criteria (jsonb) | which criteria matched (ingredient, strength, form, route) |
| differences (jsonb) | brand/pack/manufacturer differences shown to reviewer |
| match_score | optional |
| status | `pending|approved|rejected` (default `pending`) |
| reviewed_by, reviewed_at, review_note | required when status ≠ pending |
Constraint: `source ≠ candidate`; only users with pharmacist permission can change status.

### alert
| Field | Notes |
|---|---|
| id, chain_id, branch_id, product_id (nullable) | |
| type | `stockout_risk|stale_data|data_quality|…` |
| severity, status (`open|acknowledged|resolved`), message | |
| created_at, acknowledged_by/at, resolved_at | |

### audit_log (minimal)
`id, chain_id, actor_id, action, object_type, object_id, at, diff (jsonb)`.
FR-17 is assigned to a dedicated `audit` app (ADR-0014). Audited actions at minimum: membership create/change/deactivate, alternative approve/reject, threshold changes, and stock records/adjustments. The audit row is written in the same transaction as the action it records, so a failed action leaves no audit row. Audit rows are append-only: no endpoint, admin action or management command updates or deletes them, and the application role (`pharmacy_app`) has `SELECT, INSERT` only, no `UPDATE` or `DELETE` (ADR-0016 c/e). The insert is direct, inside the action's transaction; RLS enforces `chain_id = app.current_chain` and `actor_id = app.current_user`, and a database CHECK allow-lists the action. Platform commands and the seed loader take `--actor` (an active staff user) and set `app.current_user` to that actor in their transaction before the audit insert, so the `WITH CHECK` passes; without a valid actor they refuse and write no audit row (ADR-0016 f/g). There is no `SECURITY DEFINER` write function. `SELECT` is limited to an active `chain_admin` of the current chain. Diffs contain user ids only; no email, full name or other personal data (ADR-0015). Audit retention uses configuration settings (the 90-day log and chain-lifetime audit defaults are ASSUMPTION); Q16 part 1 is decided in ADR-0015. Django admin must not expose tenant data: no staff user, including the platform admin, can list or open tenant data in the admin, and the only admin-reachable objects are chains and the bootstrap of the first `chain_admin`; the admin path is covered by the cross-tenant leakage suite.

### Future (not created now): batch
`batch(id, chain_id, product_id, lot_no, expiry_date, …)`; `inventory_transaction.batch_id` and a `batch_stock` table. Reserving the nullable column now avoids a painful migration; no other batch logic is built.

---

## 3. Key Constraints & Integrity

- Tenant-consistency: child rows must share `chain_id` with parents (composite FKs `(chain_id, id)` where practical, otherwise service-level checks + tests). Branch, product, supplier and assortment expose `UNIQUE(chain_id, id)` so the composite FKs are possible.
- `UNIQUE(chain_id, code)` on product/supplier/branch, `UNIQUE(chain_id, sku)`, `UNIQUE(branch_id, product_id)` on snapshot, `UNIQUE(chain_id, branch_id, product_id)` on assortment.
- `UNIQUE(branch_id, business_date)` on `branch_reporting_day`; `chain_id` is required and must equal the branch's `chain_id` (composite FK, Q23).
- Membership: `UNIQUE(user_id, chain_id, branch_id, role)` `NULLS NOT DISTINCT`; CHECK role allow-list and branch scope; composite FK `(chain_id, branch_id)` to the branch (ADR-0017 f).
- Ledger is append-only: the app role has no `UPDATE`/`DELETE` grant on `inventory_transaction`, and no application write path updates or deletes it (decided in ADR-0016 c, no longer deferred).
- RLS, required in P4 (D2, ADR-0008) and decided in ADR-0016 d: every tenant table has `ENABLE` + `FORCE ROW LEVEL SECURITY`, `USING` and `WITH CHECK` with
  `chain_id = nullif(current_setting('app.current_chain', true), '')::uuid`; on `chain` the column is `id`. `membership` also has a self-select policy on `app.current_user` that is `FOR SELECT` only (never `FOR ALL`), so its `USING` is never a `WITH CHECK` and membership writes remain under the tenant policy. No setting ⇒ zero rows for `pharmacy_app`.
- Roles: `pharmacy_owner` owns the schema and runs migrations/loader/platform commands; `pharmacy_app` owns nothing, has `NOSUPERUSER`, `NOBYPASSRLS`, and per-table grants. `DATABASE_URL` is the app role; `DATABASE_ADMIN_URL` is the owner (ADR-0016 c).

## 4. Indexing (initial)
- Ledger: `(chain_id, branch_id, product_id, occurred_at DESC)`.
- Snapshot: `(chain_id, freshness_status)`, `(branch_id, product_id)`.
- Forecast: `(chain_id, risk_level)`, `(branch_id, product_id, computed_at DESC)`.
- Suggestion: `(chain_id, status)`.
- Membership: `(chain_id, role, is_active)` for the last-admin check and administration.
- Data quality: `(chain_id, issue_type)`, `(chain_id, business_date)`.
- Audit: `(chain_id, at DESC)`.

## 5. Intentional Synthetic Data Defects (stored in data, detected by the system)
Missing `as_of`; very old `as_of`; negative quantity; duplicate transactions (same `external_ref` or identical rows); transactions with future dates; unknown/unmapped product codes; sales without a reporting record (Q23); branch that stops reporting; sudden spikes/outliers; zero-sales long gaps; missing lead time; inconsistent strength units. Each defect type must be traceable and covered by a test. `quality_flags` currently exists only on `inventory_snapshot` (section 2); transaction- and reporting-tied defects are stored in `data_quality_issue` (ADR-0017 c).

Reporting-day defects (Q23, ADR-0009): *branch that stops reporting* means no `branch_reporting_day` rows after some date; *zero-sales long gaps* means reporting rows exist but no sales. A sale or return on a date with no reporting row is a data-quality inconsistency (flagged, day excluded from demand averages, transaction kept; returns are included by ADR-0011). Late reports are accepted (see `branch_reporting_day`). The flag for that inconsistency is not stored on `inventory_snapshot`; it is a `data_quality_issue` with the P2 identity (ADR-0017 c), linked to the branch and date rather than to a mandatory reporting row.

Sales without a reporting record is an explicit defect type supported by the P2 defect injector. In the P2 output it appears as a Data Quality Issue tied to `branch_id` and `business_date`; it does not assume that a `branch_reporting_day` record exists for that date. It has a configured injection rate and a test that verifies it is detected. This is the representation in the P2 output; the permanent storage is now decided in ADR-0017 c (`data_quality_issue` with the P2 identity).

A return without a reporting record is the same inconsistency and is detected like a sale (ADR-0011), but the P2 defect injector does not inject returns without a reporting record. No separate defect types are added for sales outside the assortment or for returns exceeding sales (ADR-0011); the validators detect these inconsistencies where applicable.

## 6. Deliberately NOT included (avoid over-engineering)
Pricing/cost, purchase orders, patients/prescriptions, multi-warehouse, pack-size conversion, soft-delete history tables, event sourcing, partitioning (revisit if ledger grows large), per-product partial reporting status (Q23: branch-level reporting only in the MVP).

## 7. Decided in P4 and remaining open points
Decided in P4 on 2026-12-11: UUID internal keys with P2 public codes (ADR-0017 a); where data-quality defects are stored, including the flag for a sale without a reporting row (ADR-0017 c); the permanent return condition (ADR-0017 b); permanent assortment storage, current period only (ADR-0017 d); the role/environment/tenant-context model (ADR-0016); `forecast_result` (P5), `alternative_suggestion` (P6) and `alert` (P7) are deferred and are not created in P4 (ADR-0017 e). `batch` remains future.

Still open: Q8 window interpretation and the minimum reported days (P5); negative net daily demand and stockout-censored demand (P5, ADR-0011); the ground-truth sidecar beyond lost demand (ADR-0011); and any future assortment history, which needs a new ADR and migration.
