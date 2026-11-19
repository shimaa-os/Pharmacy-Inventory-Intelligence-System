# DATABASE_DESIGN — Pharmacy Inventory Intelligence System

Status: DRAFT — all content PROVISIONAL until reviewed (see OPEN_QUESTIONS.md). `accounts.0001_initial` has been generated and was applied and tested on PostgreSQL 17 in disposable CI infrastructure only (GitHub Actions run 44167125574 (commit 2368dee): all 16 PostgreSQL constraint tests passed). It has NOT been applied or tested on a local PostgreSQL, Docker, Supabase or production, nor on other PostgreSQL versions or locale/collation configurations; no other migrations exist. PostgreSQL. Names are proposals.
Convention: every tenant-owned table has `chain_id` (FK → chain), `created_at`, `updated_at`. PKs are UUIDs (or bigint — minor, Q-detail). All timestamps `timestamptz` in UTC.

---

## 1. Entity-Relationship Overview

```
Chain 1───* Branch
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
| settings (jsonb) | threshold defaults: freshness hours (Q5, accepted 2026-11-19 in ADR-0007; the 24–72h status is Q22, still OPEN), target cover days (Q7, accepted in ADR-0007), safety days — **safety stock is still OPEN (Q7)** |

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
- `membership`: id, user_id, chain_id, branch_id (nullable = all branches), role (`chain_admin|purchasing_manager|branch_manager|pharmacist|analyst`).
Role set is an **assumption** (Q2). Platform admin is a Django staff flag, not a tenant role.

### active_ingredient
| Field | Notes |
|---|---|
| id, name (normalized), code (optional, e.g. ATC) | Global reference or per-chain? **Q4**. Proposed: global read-only reference, products reference it. |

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
Rule: a UI/API consumer must treat only `fresh` as confirmed stock.

### inventory_transaction  (append-only ledger)
| Field | Notes |
|---|---|
| id, chain_id, branch_id, product_id | |
| type | `sale|receipt|adjustment|transfer_in|transfer_out|return|write_off` |
| quantity_delta | signed |
| occurred_at | business time (nullable/invalid in defect cases) |
| recorded_at | system time |
| external_ref | idempotency / dedup key (`UNIQUE(chain_id, external_ref)` where not null) |
| batch_id | **nullable, reserved for future batch tracking** |
No UPDATE/DELETE in application code; corrections = new rows.
Indexes: `(chain_id, branch_id, product_id, occurred_at)`.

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
`id, chain_id, actor_id, action, object_type, object_id, at, diff (jsonb)` — at least for suggestion reviews and role changes.

### Future (not created now): batch
`batch(id, chain_id, product_id, lot_no, expiry_date, …)`; `inventory_transaction.batch_id` and a `batch_stock` table. Reserving the nullable column now avoids a painful migration; no other batch logic is built.

---

## 3. Key Constraints & Integrity

- Tenant-consistency: child rows must share `chain_id` with parents (composite FKs `(chain_id, id)` where practical, otherwise service-level checks + tests).
- `UNIQUE(chain_id, sku)`, `UNIQUE(chain_id, branch.code)`, `UNIQUE(branch_id, product_id)` on snapshot.
- Ledger is append-only (no UPDATE/DELETE grants for app role is a possible hardening step).
- Optional RLS policy per table: `chain_id = current_setting('app.current_chain')::uuid` (D2).

## 4. Indexing (initial)
- Ledger: `(chain_id, branch_id, product_id, occurred_at DESC)`.
- Snapshot: `(chain_id, freshness_status)`, `(branch_id, product_id)`.
- Forecast: `(chain_id, risk_level)`, `(branch_id, product_id, computed_at DESC)`.
- Suggestion: `(chain_id, status)`.

## 5. Intentional Synthetic Data Defects (stored in data, detected by the system)
Missing `as_of`; very old `as_of`; negative quantity; duplicate transactions (same `external_ref` or identical rows); transactions with future dates; unknown/unmapped product codes; branch that stops reporting; sudden spikes/outliers; zero-sales long gaps; missing lead time; inconsistent strength units. Each defect type must be traceable via `quality_flags` and covered by a test.

## 6. Deliberately NOT included (avoid over-engineering)
Pricing/cost, purchase orders, patients/prescriptions, multi-warehouse, pack-size conversion, soft-delete history tables, event sourcing, partitioning (revisit if ledger grows large).

## 7. Open design points
Global vs per-chain catalog (Q4) · UUID vs bigint PKs · whether snapshots are stored or always derived from the ledger (proposal: stored snapshot + ledger, because real systems usually report snapshots with timestamps, and derived-only would hide staleness).
