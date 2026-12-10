# DATABASE_DESIGN — Pharmacy Inventory Intelligence System

Status: APPROVED as the P1 baseline design (P1 sign-off by the owner, 2026-11-20). Items marked proposal, assumption or OPEN, and table and field names, stay proposals until decided (P4 decides the schema); open questions stay recorded in OPEN_QUESTIONS.md. `accounts.0001_initial` has been generated. Its PostgreSQL constraint tests passed on PostgreSQL 17 in disposable CI infrastructure (first in GitHub Actions run 44167125574, commit 2368dee, with 16 tests; the suite now has 17 and runs on every pull request). Migrations have been applied only to disposable databases: the CI PostgreSQL service and, on 2026-11-18, the local Docker Compose database (README); the constraint tests were not run on the compose database. Nothing has been applied to a shared, Supabase or production database, and nothing was tested on other PostgreSQL versions or locale/collation configurations; no other migrations exist. Names are proposals.
Convention: every tenant-owned table has `chain_id` (FK → chain), `created_at`, `updated_at`. PKs are UUIDs (or bigint — minor, Q-detail). All timestamps `timestamptz` in UTC.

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
| id | PK |
| name | unique |
| is_active | soft-disable a tenant |
| settings (jsonb) | threshold defaults: freshness hours (Q5, accepted 2026-11-19 in ADR-0007; the 24–72h status is Q22, decided 2026-11-20 in ADR-0013), target cover days (Q7, accepted in ADR-0007), safety days — **safety stock is still OPEN (Q7)** |

### branch
| Field | Notes |
|---|---|
| id, chain_id | FK chain |
| code | unique per chain |
| name, city/region | free text |
| is_active | |
Constraint: `UNIQUE(chain_id, code)`.

### user / membership
- `user`: id (bigint), email (system-wide case-insensitive unique via `Lower(email)`; `CHECK` non-empty, lower-case and printable-ASCII-only — prototype policy, see `docs/design/ACCOUNTS_USER.md`), full_name, password hash, is_active, is_staff, date_joined. **No tenant fields** (Q17 decided: option (c); see `docs/design/ACCOUNTS_USER.md`).
- `membership`: id, user_id, chain_id, branch_id, role (`chain_admin|purchasing_manager|branch_manager|pharmacist|analyst`), is_active, created_at.
  `UNIQUE(user_id, chain_id, branch_id, role)` with `nulls_distinct=False`, so one user may hold several roles in the same branch (for example `branch_manager` and `pharmacist`). Re-adding a role that exists as an inactive membership reactivates that row; it never creates a duplicate. Authorization is evaluated per membership as a `(role, scope)` pair: an action on a branch is allowed only if a single active membership grants it on that branch (or chain-wide, for chain-level roles), and permissions and scopes from different memberships are never combined. `branch_id` is **null** for `chain_admin`, `purchasing_manager` and `analyst` (chain-wide), and **non-null** for `branch_manager` and `pharmacist` (ADR-0014). One active chain per user is a service-level MVP rule (Q3, ADR-0007). Nobody may create, change or deactivate their own memberships, and the last active `chain_admin` of a chain cannot be deactivated or demoted; break-glass lets the platform admin replace a `chain_admin` only when no active `chain_admin` can act, with the platform admin as the audited actor (ADR-0014).
Role set decided (Q2, ADR-0007); membership shape and permission matrix decided in [ADR-0014](adr/0014-permission-matrix-and-membership-rules.md). Platform admin is a Django staff flag, not a tenant role, and never bypasses tenant resolution. Users are deactivated, never deleted, so the audit trail keeps its actor references.

### active_ingredient
| Field | Notes |
|---|---|
| id, name (normalized), code (optional, e.g. ATC) | Global read-only reference; products reference it (Q4, decided 2026-11-19, ADR-0007). |

### product
| Field | Notes |
|---|---|
| id, chain_id | |
| sku / internal_code | `UNIQUE(chain_id, sku)` |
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
- `supplier`: id, chain_id, name.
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
| external_ref | idempotency / dedup key (`UNIQUE(chain_id, external_ref)` where not null) |
| batch_id | **nullable, reserved for future batch tracking** |
No UPDATE/DELETE in application code; corrections = new rows.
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
  means "not carried"; it never means "no data".
- **Representation of the return condition in the permanent ledger.** The current `quantity_delta` is a
  single signed number and the design has no return-condition field. How `inventory_transaction`
  stores restockable and non-restockable units is decided in P4.

### branch_reporting_day  (Q23, decided 2026-11-19, [ADR-0009](adr/0009-branch-reporting-day.md))
Records that a branch **submitted its sales data for one business date**: one row per branch per date.
Field names and the `source` values are suggestions that follow the conventions of this document.

| Field | Notes |
|---|---|
| id | PK (type follows the open UUID/bigint point in section 7) |
| chain_id | Proposal, following the tenant-owned-table convention above. If present it must equal `branch.chain_id` |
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
because the problem concerns sales and reporting, not stock. The design must link the data-quality issue to the
reporting day or to the ingestion operation. That design does not exist yet and will be part of P4.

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
FR-17 is assigned to a dedicated `audit` app (ADR-0014). Audited actions at minimum: membership create/change/deactivate, alternative approve/reject, threshold changes, and stock records/adjustments. The audit row is written in the same transaction as the action it records, so a failed action leaves no audit row. Audit rows are append-only: no endpoint, admin action or management command updates or deletes them, and the application database role has no `UPDATE` or `DELETE` privilege on the audit table (P4 implements this with the role split decided for RLS). Diffs contain user ids only; no email, full name or other personal data (ADR-0015). Audit retention uses configuration settings (the 90-day log and chain-lifetime audit defaults are ASSUMPTION); Q16 part 1 is decided in ADR-0015. Django admin must not expose tenant data: no staff user, including the platform admin, can list or open tenant data in the admin, and the only admin-reachable objects are chains and the bootstrap of the first `chain_admin`; the admin path is covered by the cross-tenant leakage suite.

### Future (not created now): batch
`batch(id, chain_id, product_id, lot_no, expiry_date, …)`; `inventory_transaction.batch_id` and a `batch_stock` table. Reserving the nullable column now avoids a painful migration; no other batch logic is built.

---

## 3. Key Constraints & Integrity

- Tenant-consistency: child rows must share `chain_id` with parents (composite FKs `(chain_id, id)` where practical, otherwise service-level checks + tests).
- `UNIQUE(chain_id, sku)`, `UNIQUE(chain_id, branch.code)`, `UNIQUE(branch_id, product_id)` on snapshot.
- `UNIQUE(branch_id, business_date)` on `branch_reporting_day`; a `chain_id` on that table, if present, must equal the branch's `chain_id` (Q23).
- Ledger is append-only (no UPDATE/DELETE grants for app role is a possible hardening step).
- RLS policy per table, required in P4 (D2, ADR-0008): `chain_id = current_setting('app.current_chain')::uuid` (D2).

## 4. Indexing (initial)
- Ledger: `(chain_id, branch_id, product_id, occurred_at DESC)`.
- Snapshot: `(chain_id, freshness_status)`, `(branch_id, product_id)`.
- Forecast: `(chain_id, risk_level)`, `(branch_id, product_id, computed_at DESC)`.
- Suggestion: `(chain_id, status)`.

## 5. Intentional Synthetic Data Defects (stored in data, detected by the system)
Missing `as_of`; very old `as_of`; negative quantity; duplicate transactions (same `external_ref` or identical rows); transactions with future dates; unknown/unmapped product codes; sales without a reporting record (Q23); branch that stops reporting; sudden spikes/outliers; zero-sales long gaps; missing lead time; inconsistent strength units. Each defect type must be traceable and covered by a test. `quality_flags` currently exists only on `inventory_snapshot` (section 2); where the defects tied to transactions or to reporting are stored is not decided yet and will be designed in P4.

Reporting-day defects (Q23, ADR-0009): *branch that stops reporting* means no `branch_reporting_day` rows after some date; *zero-sales long gaps* means reporting rows exist but no sales. A sale or return on a date with no reporting row is a data-quality inconsistency (flagged, day excluded from demand averages, transaction kept; returns are included by ADR-0011). Late reports are accepted (see `branch_reporting_day`). The flag for that inconsistency is not stored on `inventory_snapshot`; it must link to the reporting day or the ingestion operation (not designed yet; part of the P4 database design).

Sales without a reporting record is an explicit defect type supported by the P2 defect injector. In the P2 output it appears as a Data Quality Issue tied to `branch_id` and `business_date`; it does not assume that a `branch_reporting_day` record exists for that date. It has a configured injection rate and a test that verifies it is detected. This is the representation in the P2 output only; it is not a decision about the schema or permanent storage, and the permanent storage design of defects stays in P4.

A return without a reporting record is the same inconsistency and is detected like a sale (ADR-0011), but the P2 defect injector does not inject returns without a reporting record. No separate defect types are added for sales outside the assortment or for returns exceeding sales (ADR-0011); the validators detect these inconsistencies where applicable.

## 6. Deliberately NOT included (avoid over-engineering)
Pricing/cost, purchase orders, patients/prescriptions, multi-warehouse, pack-size conversion, soft-delete history tables, event sourcing, partitioning (revisit if ledger grows large), per-product partial reporting status (Q23: branch-level reporting only in the MVP).

## 7. Open design points
UUID vs bigint PKs (P4) · where data-quality defects tied to transactions or to reporting are stored, including the flag for a sale without a reporting row (not on `inventory_snapshot`; linked to the reporting day or the ingestion operation; to be designed in P4) · Q8 window interpretation and the minimum reported days (P5) · the P2 design points left open by ADR-0010 are decided in ADR-0011 (tier-based assortment, daily aggregated transactions) · for P4: the permanent representation of the return condition (restockable and non-restockable units) and whether the assortment is stored permanently.
