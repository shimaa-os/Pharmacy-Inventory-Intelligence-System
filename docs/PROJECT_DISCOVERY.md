# PROJECT_DISCOVERY — Pharmacy Inventory Intelligence System

Status: DRAFT — PROVISIONAL. Unreviewed assumptions are not approved decisions (see OPEN_QUESTIONS.md). **P0 sign-off (owner, 2026-11-20):** this document, including its Out of Scope list, is approved as the baseline for the current scope. This does not make the other assumptions final decisions, does not close any OPEN question, and the document keeps its DRAFT label. The open questions that are explicitly deferred are listed in OPEN_QUESTIONS.md, section "Explicit deferrals". The P0 sign-off is separate from the P1 sign-off, which covers ARCHITECTURE_PROPOSAL.md, DATABASE_DESIGN.md and the test strategy.
Legend: **[GIVEN]** = stated in the task brief · **[ASSUMPTION]** = my proposal, needs approval · **[QUESTION]** = see OPEN_QUESTIONS.md · **[DECIDED]** = decided by the owner (the cited Q or ADR)

---

## 1. Project Understanding

A system for **pharmacy chains with multiple branches** that:

1. Detects products at risk of running out of stock. [GIVEN]
2. Estimates stock coverage and replenishment needs. [GIVEN]
3. Suggests potential medication alternatives from matching criteria (always pharmacist-reviewed). [GIVEN]
4. Lays the foundation for future batch and expiry tracking. [GIVEN]

Scope: **prototype on synthetic data**, not production. No external pharmacy APIs may be assumed. [GIVEN]

### Out of scope for the prototype
Approved by the owner as the scope baseline at the P0 sign-off (2026-11-20). The tags below show where each item came from; the approval does not change them.
- Real patient data, prescriptions, dispensing records tied to people, and any individual health data are an explicit non-goal. Adding any of them requires a new ADR and a fresh legal review (Q16 part 1, [ADR-0015](adr/0015-data-protection-audit-and-logging.md)). [DECIDED: ADR-0015]
- Automatic purchase-order placement with suppliers. [DECIDED: reorder suggestions only, Q14, ADR-0007]
- Point-of-sale integration, payments, pricing/billing. [ASSUMPTION]
- Actual batch/expiry logic (only the model is prepared for it). [GIVEN]
- Any clinical decision making: the system *suggests*, a pharmacist *decides*. [GIVEN]

---

## 2. Core Business Entities

| Entity | Meaning | Notes |
|---|---|---|
| Chain (Tenant) | A pharmacy company; the unit of data isolation | Top-level boundary |
| Branch | A physical pharmacy of a chain | Belongs to exactly one chain |
| Product | A sellable medication/item (a specific pack/SKU) | Per chain; active ingredients are a global reference (Q4, decided 2026-11-19, ADR-0007) |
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

## 3. User Roles & Permissions [roles DECIDED: Q2, ADR-0007 · permission matrix DECIDED: ADR-0014]

| Role | Scope | Permissions |
|---|---|---|
| Platform Admin | Whole system (dev/ops only), as a Django staff flag | Creates chains and the first `chain_admin` only; no access to chain data; the staff flag never bypasses tenant resolution |
| Chain Admin | One chain, all branches | View stock/forecasts and replenishment suggestions; configure thresholds (audited); manage branches; manage users and memberships; view the audit log and other users' emails |
| Purchasing Manager | One chain, all branches | View stock/forecasts; view and act on replenishment suggestions; configure thresholds (audited) |
| Branch Manager | One branch (several branches means several memberships) | View stock/forecasts and replenishment suggestions for own branch; record/adjust stock for own branch |
| Pharmacist | One branch (several branches means several memberships) | View stock/forecasts for own branch; record/adjust stock for own branch; approve/reject alternatives for own branch |
| Read-only Analyst | One chain, all branches | View stock/forecasts and replenishment suggestions |

Rules: a user's link to a chain/branch exists only through `Membership` (Q17 **decided by owner 2026-11-17: option (c)**; see `docs/design/ACCOUNTS_USER.md`). A user belongs to **one chain** (Q3, decided 2026-11-19, ADR-0007). `Membership` is unique on `(user, chain, branch, role)` with `nulls_distinct=False`, so one user may hold several roles in the same branch; `branch_manager` and `pharmacist` memberships require a non-null branch, while `chain_admin`, `purchasing_manager` and `analyst` memberships require a null branch. Authorization is evaluated per membership as a `(role, scope)` pair: an action on a branch is allowed only if a single active membership grants that action on that branch (or chain-wide, for chain-level roles), and permissions and scopes from different memberships are never combined. Re-adding a role that exists as an inactive membership reactivates that row; it never creates a duplicate. Chain isolation (NFR-01) applies regardless: a chain-level role must never see another chain's data. Only the Pharmacist role approves or rejects alternatives (Q2, ADR-0007). Nobody may create, change or deactivate their own memberships, and the last active `chain_admin` of a chain cannot be deactivated or demoted. Break-glass: the platform admin may replace the `chain_admin` of a chain only when no active `chain_admin` can act, and the action is audited with the platform admin as actor. Users are deactivated, never deleted, to keep the audit trail intact. FR-17 is assigned to a dedicated `audit` app; audited actions at minimum are membership create/change/deactivate, alternative approve/reject, threshold changes and stock records/adjustments. Audit rows are append-only: no endpoint, admin action or management command updates or deletes them, and the application database role has no `UPDATE` or `DELETE` privilege on the audit table; audit retention and personal data in audit diffs are governed by Q16 part 1, decided in [ADR-0015](adr/0015-data-protection-audit-and-logging.md). Platform admin is a Django staff flag, not a tenant role, and it never bypasses tenant resolution. Django admin must not expose tenant data: no staff user, including the platform admin, can list or open tenant data in the admin, and the only admin-reachable objects are chains and the bootstrap of the first `chain_admin`. The permission matrix and these rules are decided in [ADR-0014](adr/0014-permission-matrix-and-membership-rules.md).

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

1. Inventory data older than a **freshness threshold** is `stale` and must not be used as confirmed stock. The thresholds are 24h fresh and >72h stale, configurable per chain (Q5, ADR-0007); the status between 24h and 72h is still OPEN (Q22).
2. Coverage computed from stale/unknown data is displayed as an *estimate with a warning*, never as fact.
3. Alternatives must match on the same active-ingredient set, strength, dosage form and route (Q6, decided 2026-11-19, ADR-0007); differences (brand, pack size, manufacturer) are shown. Who signs off pharmaceutically, and whether biologics or controlled drugs are excluded, are still OPEN (Q6).
4. An alternative is **never** auto-applied; status starts `pending` and needs pharmacist action.
5. Inventory transactions are immutable; corrections are new compensating transactions.
6. A user can only see data of their own chain (and branch scope, if restricted).
7. Negative or impossible stock in data is flagged as a data-quality issue, not silently corrected.
8. Sales reporting is recorded per branch and business date (`branch_reporting_day`, Q23, ADR-0009). A reported day with no sales and no returns is zero (a day with only returns has negative net demand, handled in P5, ADR-0011); a day with no report is unknown and is excluded from demand averages; sales or returns on a day with no report are a data-quality inconsistency (flagged, day excluded, transactions kept; returns are included by ADR-0011). An inventory snapshot alone is not a sales report.
9. Demand and stock are separate (Q12, ADR-0011). Net demand = sold units − returned units, counting all returned units whether or not they are restockable. Stock: EndingStock = OpeningStock + Receipts + RestockedUnits − SoldUnits, so only restockable returns increase stock. "Restockable" is not the same concept as the "sellable unit" of A5.

---

## 8. Assumptions (decided items are marked)

The P0 sign-off does not turn the assumptions that are not marked DECIDED into decisions.
- A1. **DECIDED (Q3, ADR-0007):** a user belongs to one chain. Q17 is decided: option (c), link only through `Membership`.
- A2. Branch-level data restriction is optional, chain-level is mandatory.
- A3. Consumption is derived from `sale`-type transactions, net of returns (all returned units; Q12, ADR-0011), not from reservations/orders.
- A4. Lead time is defined per supplier (or per product-supplier) and may be missing.
- A5. **DECIDED (Q13, Q24, ADR-0007):** all quantities are whole "sellable units" per product (no pack/strip conversion in MVP).
- A6. **DECIDED (Q4, ADR-0007):** products are per chain; active ingredients are a global reference.
- A7. **DECIDED (Q10, ADR-0007):** English only first; strings kept externalized.
- A8. Synthetic data will include controlled defects: missing timestamps, stale snapshots, duplicate transactions, negative stock, unknown product codes, branches that stop reporting, outliers/spikes, inconsistent units.

## 9. Missing Information
See `OPEN_QUESTIONS.md`, including its section "Explicit deferrals" (P0 sign-off, 2026-11-20): deferred questions stay OPEN.
