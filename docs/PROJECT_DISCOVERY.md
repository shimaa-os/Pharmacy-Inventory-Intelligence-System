# PROJECT_DISCOVERY — Pharmacy Inventory Intelligence System

Status: DRAFT — PROVISIONAL. Unreviewed assumptions are not approved decisions (see OPEN_QUESTIONS.md).
Legend: **[GIVEN]** = stated in the task brief · **[ASSUMPTION]** = my proposal, needs approval · **[QUESTION]** = see OPEN_QUESTIONS.md

---

## 1. Project Understanding

A system for **pharmacy chains with multiple branches** that:

1. Detects products at risk of running out of stock. [GIVEN]
2. Estimates stock coverage and replenishment needs. [GIVEN]
3. Suggests potential medication alternatives from matching criteria (always pharmacist-reviewed). [GIVEN]
4. Lays the foundation for future batch and expiry tracking. [GIVEN]

Scope: **prototype on synthetic data**, not production. No external pharmacy APIs may be assumed. [GIVEN]

### Out of scope for the prototype
- Real patient data, prescriptions, dispensing records tied to people. [ASSUMPTION]
- Automatic purchase-order placement with suppliers. [ASSUMPTION]
- Point-of-sale integration, payments, pricing/billing. [ASSUMPTION]
- Actual batch/expiry logic (only the model is prepared for it). [GIVEN]
- Any clinical decision making: the system *suggests*, a pharmacist *decides*. [GIVEN]

---

## 2. Core Business Entities

| Entity | Meaning | Notes |
|---|---|---|
| Chain (Tenant) | A pharmacy company; the unit of data isolation | Top-level boundary |
| Branch | A physical pharmacy of a chain | Belongs to exactly one chain |
| Product | A sellable medication/item (a specific pack/SKU) | Chain-level or global catalog — **[QUESTION Q4]** |
| Active Ingredient | Generic substance used for alternative matching | Needed for alternatives |
| Supplier | Source of replenishment | Optional in MVP (lead time lives here) |
| Inventory Snapshot | Latest known quantity of a product at a branch, **with timestamp** | Never assumed current without freshness check |
| Inventory Transaction | Immutable ledger line (sale, receipt, adjustment, transfer…) | Source for consumption history |
| Branch Reporting Day | Record that a branch submitted its sales data for one business date | Separates a reported zero-sales day from a missing day (Q23, ADR-0009) |
| Forecast / Coverage Result | Computed days-of-cover and reorder suggestion | Derived, reproducible |
| Alternative Suggestion | Proposed substitute for a product, with review status | Requires pharmacist review |
| Alert | A raised risk (low stock, stale data, etc.) | Derived from rules |
| User / Role | Authenticated person and permissions | Global `User` identity (Q17 decided: option (c)); chain/branch scope only via `Membership` (P4) |
| Batch (future) | Lot with expiry date | Modelled later, schema leaves room |

---

## 3. User Roles & Permissions [ASSUMPTION — all roles need approval, Q2]

| Role | Scope | Can do |
|---|---|---|
| Platform Admin | Whole system (dev/ops only) | Manage chains, no routine access to chain data |
| Chain Admin | One chain | Manage branches/users, view all branches, configure thresholds |
| Inventory / Purchasing Manager | One chain | View all branches' stock, forecasts, replenishment suggestions |
| Branch Manager | One branch | View/record stock for own branch, see own alerts |
| Pharmacist | One branch (or several) | View stock, **review/approve/reject alternative suggestions** |
| Read-only Analyst | One chain | View dashboards only |

Rules: a user's link to a chain/branch exists only through `Membership` (Q17 **decided by owner 2026-11-17: option (c)**; see `docs/design/ACCOUNTS_USER.md`). Whether one user may belong to **several** chains remains **OPEN (Q3)**; the MVP forbids it by a service-level rule. Chain isolation (NFR-01) applies regardless: a chain-level role must never see another chain's data. Only Pharmacist (and above, if approved) may approve alternatives. [ASSUMPTION]

---

## 4. Main Workflows

1. **Data ingestion (prototype):** synthetic generator → loads chains, branches, products, transactions, snapshots, branch reporting days (with deliberate quality defects).
2. **Stock monitoring:** system evaluates each branch-product: freshness → coverage → risk status.
3. **Replenishment review:** manager sees at-risk products, estimated days of cover, suggested reorder quantity, and the data confidence behind it.
4. **Alternative review:** when a product is at risk/unavailable, system proposes candidates → pharmacist approves/rejects → decision recorded with who/when.
5. **Alerting:** alerts raised on risk and on stale/low-quality data; acknowledged by users.
6. **Admin:** chain admin manages users/branches/thresholds.

---

## 5. Functional Requirements

| ID | Requirement |
|---|---|
| FR-01 | Support multiple chains with strict data isolation |
| FR-02 | Support multiple branches per chain |
| FR-03 | Maintain a product catalog with active ingredient, strength, dosage form, route |
| FR-04 | Record inventory transactions as an append-only ledger |
| FR-05 | Maintain latest inventory snapshot per branch-product with `as_of` timestamp |
| FR-06 | Classify each snapshot's freshness: `fresh` / `stale` / `unknown` |
| FR-07 | Compute average daily consumption from transaction history |
| FR-08 | Compute days of cover = confirmed stock ÷ daily consumption |
| FR-09 | Flag products at risk of stock-out using configurable thresholds |
| FR-10 | Suggest replenishment quantity (uses lead time, target cover) |
| FR-11 | Suggest alternatives using matching criteria; show match reasons |
| FR-12 | Alternative suggestions carry a review status (`pending/approved/rejected`) and reviewer |
| FR-13 | Dashboard of risk by branch/product with data-confidence indicators |
| FR-14 | Alerts with acknowledgement |
| FR-15 | Role-based access control |
| FR-16 | Synthetic data generator, reproducible by seed, with intentional defects |
| FR-17 | Audit trail of approvals and key changes |

---

## 6. Non-Functional Requirements

| ID | Requirement |
|---|---|
| NFR-01 | **Tenant isolation:** no query path may return another chain's data; verified by automated tests |
| NFR-02 | **Data honesty:** stale/unknown data is never shown as confirmed stock |
| NFR-03 | **Testability:** business logic (forecast, matching, freshness) is pure and unit-testable without HTTP/DB |
| NFR-04 | **Reproducibility:** same data + same parameters → same forecast; synthetic data reproducible by seed |
| NFR-05 | **Explainability:** every risk/alternative result shows its inputs and reasoning |
| NFR-06 | **Simplicity:** one backend service, one database; no microservices |
| NFR-07 | **Security:** authenticated API, least-privilege roles, secrets outside repo |
| NFR-08 | **Supported system scale (prototype):** dashboards responsive for ~10² branches / ~10⁴ products [ASSUMPTION, not confirmed]. Independent of the P2 synthetic dataset size (Q9). A measurable response-time target is deferred to P8, which tests performance on a separate scale profile (ADR-0010) |
| NFR-09 | **Extensibility:** schema and modules leave room for batches/expiry and ML forecasting |
| NFR-10 | **Observability (basic):** structured logs, request IDs |

---

## 7. Business Rules

1. Inventory data older than a **freshness threshold** is `stale` and must not be used as confirmed stock. The threshold value is **[QUESTION Q5]**.
2. Coverage computed from stale/unknown data is displayed as an *estimate with a warning*, never as fact.
3. Alternatives must match on defined criteria (proposal): same active ingredient(s), same strength, same dosage form, same route; differences (brand, pack size, manufacturer) are shown. Exact criteria need pharmaceutical sign-off — **[QUESTION Q6]**.
4. An alternative is **never** auto-applied; status starts `pending` and needs pharmacist action.
5. Inventory transactions are immutable; corrections are new compensating transactions.
6. A user can only see data of their own chain (and branch scope, if restricted).
7. Negative or impossible stock in data is flagged as a data-quality issue, not silently corrected.
8. Sales reporting is recorded per branch and business date (`branch_reporting_day`, Q23, ADR-0009). A reported day with no sales and no returns is zero (a day with only returns has negative net demand, handled in P5, ADR-0011); a day with no report is unknown and is excluded from demand averages; sales or returns on a day with no report are a data-quality inconsistency (flagged, day excluded, transactions kept; returns are included by ADR-0011). An inventory snapshot alone is not a sales report.
9. Demand and stock are separate (Q12, ADR-0011). Net demand = sold units − returned units, counting all returned units whether or not they are restockable. Stock: EndingStock = OpeningStock + Receipts + RestockedUnits − SoldUnits, so only restockable returns increase stock. "Restockable" is not the same concept as the "sellable unit" of A5.

---

## 8. Assumptions (all need approval)

- A1. **OPEN (Q3):** whether one user may belong to several chains is undecided; the MVP forbids it (service-level rule). Q17 is decided: option (c), link only through `Membership`.
- A2. Branch-level data restriction is optional, chain-level is mandatory.
- A3. Consumption is derived from `sale`-type transactions, net of returns (all returned units; Q12, ADR-0011), not from reservations/orders.
- A4. Lead time is defined per supplier (or per product-supplier) and may be missing.
- A5. Units: all quantities are in a single "sellable unit" per product (no pack/strip conversion in MVP).
- A6. Chains have separate product catalogs unless a shared catalog is approved (Q4).
- A7. English-only UI in MVP (Arabic/RTL later?) — Q10.
- A8. Synthetic data will include controlled defects: missing timestamps, stale snapshots, duplicate transactions, negative stock, unknown product codes, branches that stop reporting, outliers/spikes, inconsistent units.

## 9. Missing Information
See `OPEN_QUESTIONS.md`.
