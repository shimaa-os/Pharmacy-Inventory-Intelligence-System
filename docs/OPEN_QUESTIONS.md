# OPEN_QUESTIONS — Pharmacy Inventory Intelligence System

> **STATUS POLICY.** Every question and decision below is **PROVISIONAL (not reviewed)** unless it
> appears in `docs/adr/` as *Accepted*. The "My default" values are working placeholders used so
> design can proceed; they are **not approved**. Nothing here may be treated as permanently decided
> until the owner explicitly reviews it. Reviewed (explicitly accepted) items move to an ADR with the review date.

Priority: **B** = blocks a phase, **S** = should answer soon, **D** = has a safe default.
Answer inline; I will not decide these silently. "Default" is what I'd use if you say "go with your default".
P0 sign-off (owner, 2026-11-20): the questions that stay open are recorded as explicit deferrals in the section "Explicit deferrals" at the end of this file. A deferral is not a resolution.

| # | Pri | Question | Why it matters | My default |
|---|---|---|---|---|
| Q1 | B | Is the target prototype audience internal demo, investor demo, or pilot with a real chain? | Drives polish vs. rigor | **DECIDED by owner 2026-11-19:** Internal demo ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |
| Q2 | B | Are the proposed roles (Chain Admin, Purchasing Manager, Branch Manager, Pharmacist, Analyst) right? Who can approve alternatives? | RBAC design, P4/P6 | **DECIDED by owner 2026-11-19:** Pharmacist only ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)). **Permission matrix and membership rules DECIDED by owner 2026-12-10** ([ADR-0014](adr/0014-permission-matrix-and-membership-rules.md)) |
| Q3 | S | Can a user belong to more than one chain (e.g. consultants)? | Auth/tenancy model | **DECIDED by owner 2026-11-19:** No, one chain per user ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |
| Q4 | B | Product catalog: separate per chain, or shared global catalog with chain-specific overrides? Are active ingredients a global reference table? | Schema, matching, isolation | **DECIDED by owner 2026-11-19:** Per-chain products, global ingredient reference ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |
| Q5 | B | What counts as "stale" inventory data (hours/days)? Does it differ per branch/product? | Core rule: stale ≠ confirmed | **DECIDED by owner 2026-11-19:** 24h fresh, >72h stale, none ⇒ unknown (configurable per chain; same thresholds for every branch and product in the MVP) (the 24-72h gap is Q22, decided 2026-11-20: [ADR-0013](adr/0013-p3-freshness-policy-and-data-source.md)) ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |
| Q6 | B | What are the approved alternative-matching criteria? (same ingredient + strength + form + route? allow different strength/pack? combination drugs? biologics/controlled drugs excluded?) Who signs off pharmaceutically? | Patient-safety-related logic, P6 | **DECIDED by owner 2026-11-19 (matching rule only):** Same ingredient set + strength + form + route; everything else excluded. **Still OPEN:** who signs off pharmaceutically, and whether biologics/controlled drugs are excluded ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |
| Q7 | S | Risk thresholds: days of cover for `watch/at_risk/critical`; target cover days; safety stock? | Forecast outputs, alerts | **DECIDED by owner 2026-11-19:** watch <14, at_risk <7, critical <3 days; target 30 days (configurable per chain). **Still OPEN:** safety stock ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |
| Q8 | S | Forecast baseline: is a simple moving average over N days acceptable for MVP? Preferred window (e.g. 28 days)? Account for seasonality now? | P5 scope | **DECIDED by owner 2026-11-19:** Moving average, 28 days, no seasonality. **Still OPEN (for P5):** whether the 28 days are calendar days or reported days, and the minimum number of reported days needed for confidence ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |
| Q9 | D | Expected scale for the prototype (chains, branches, products, transactions)? | Indexing, synthetic volume | **DECIDED by owner 2026-11-19:** 3 chains, 10–30 branches each, ~2,000 products, 6 months of daily transactions; small seeded fixture for tests, full set for the demo ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)). **Clarified by owner 2026-11-19** ([ADR-0010](adr/0010-dataset-size-vs-supported-scale.md)): ~2,000 products **per chain** (~6,000 in total). Q9 is the P2 synthetic dataset size, not the supported system scale (NFR-08) |
| Q10 | D | UI language(s): English only, or Arabic/RTL needed from the start? | Frontend i18n cost | **DECIDED by owner 2026-11-19:** English only first; keep strings externalized ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |
| Q11 | S | Confirm roadmap order: UI prototype (P3) before DB/multi-tenancy (P4) as written? | Rework risk | **DECIDED by owner 2026-11-19:** Keep order, with stable API contract ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |
| Q12 | S | Is the transaction-based consumption (sales only) the right demand signal, or also transfers/returns? | Forecast accuracy | **DECIDED by owner 2026-11-19:** Sales only (net of returns) ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)). **Clarified by owner 2026-11-19** ([ADR-0011](adr/0011-p2-synthetic-data-design-decisions.md)): net demand = sold units minus returned units, counting all returned units whether or not they are restockable; the inventory effect uses restockable returns only |
| Q13 | D | Units: one sellable unit per product in MVP (no strip/box conversion)? | Data model simplicity | **DECIDED 2026-11-19, implicitly by the Q24 answer (not asked separately):** Yes ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |
| Q14 | D | Does the system suggest reorder quantities only, or should it generate draft purchase requests? | Scope | **DECIDED by owner 2026-11-19:** Suggestions only ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |
| Q15 | S | Inter-branch transfer suggestions (move stock from a surplus branch)? | Scope | **DECIDED by owner 2026-11-19:** Out of MVP ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |
| Q16 | D | Regulatory/compliance constraints (pharmacy rules, data protection) that apply even to the prototype? | Disclaimers, design | **DECIDED by owner 2026-11-19 (disclaimer only):** add disclaimer "decision support, not clinical advice". **Part 1 DECIDED by owner 2026-12-10:** data protection, audit content and logging ([ADR-0015](adr/0015-data-protection-audit-and-logging.md)). **Still OPEN:** parts 2 and 3, the regulatory constraints on suggesting alternatives and the privacy/compliance checklist for real data ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |

## Architectural decisions D1-D6 (ACCEPTED 2026-11-19)

Accepted by the owner on 2026-11-19: [ADR-0008](adr/0008-architecture-decisions-d1-d6.md). The recommendation text below is the original wording.

| ID | Decision | Recommendation (ACCEPTED, ADR-0008) | Trade-off |
|---|---|---|---|
| D1 | Multi-tenancy model | Shared schema + `chain_id` on every row | Simple and cheap; isolation relies on discipline + tests + RLS |
| D2 | PostgreSQL Row-Level Security | Add as defense in depth, **in P4** | Extra safety; slightly more setup/debugging complexity |
| D3 | Auth transport | httpOnly cookie (session or JWT in cookie) | Safer for browser than localStorage tokens; needs CSRF handling. **Accepted: session cookie (ADR-0008).** The interim setup from audit F3 already matches it: DRF is `SessionAuthentication`-only (no Basic), the browsable API is development-only, and `/api/v1/health/` disables authentication. |
| D4 | Supabase usage | Managed PostgreSQL only; Django owns users/roles | One authz system; forgoes Supabase Auth/realtime niceties |
| D5 | Background processing | Management command/scheduler first; worker later if needed | Less infrastructure now; recomputation is batch-style |
| D6 | Snapshot storage | Store snapshots (with `as_of`) plus ledger | Preserves staleness information; slight redundancy |

## Assumptions made (not confirmed)
- Stack (Django REST Framework, PostgreSQL, Next.js + TypeScript): **confirmed by the owner 2026-11-17**, no comparison with alternatives - see [ADR-0006](adr/0006-fixed-technology-stack.md).
- Single backend deployable (modular monolith); no microservices or multi-agent components.
- Synthetic data only; no real patient or prescription data. **Confirmed as part of the scope baseline (P0 sign-off, 2026-11-20).**
- External pharmacy APIs do not exist; data comes from generator now, files/DB adapters later. **Confirmed as part of the scope baseline (P0 sign-off, 2026-11-20).**
- NFR-08 supported system scale (~10² branches / ~10⁴ products): an independent assumption, **not confirmed**, and not confirmed by Q9; the measurable response-time target is deferred to P8 ([ADR-0010](adr/0010-dataset-size-vs-supported-scale.md)).
- Business-rule values above (thresholds, windows): the Q5 and Q7 values were accepted on 2026-11-19 and are configurable per chain; the Q8 window (28 days) was accepted too, with no statement about configurability, and how that window counts days is still OPEN ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)). The wider assumption that every business-rule value is always configurable and never hard-coded is **not confirmed**.

## Information I'd like from you (if available)
- Real examples (even anonymized/column-only) of how a pharmacy chain exports stock and sales.
- A pharmacist's view on safe substitution rules.
- Typical lead times and reorder cadence.

## Added during P1 review (all PROVISIONAL / OPEN)

| # | Question | Status |
|---|---|---|
| Q17 | **User ↔ chain relationship.** Should `accounts.User` carry a `chain` foreign key, and should it be nullable (e.g. platform admins)? Alternative: no FK on User, tenancy only via `Membership`. | **DECIDED by owner 2026-11-17: option (c)** — no tenant FK on `User`; link via `Membership` only (see `docs/design/ACCOUNTS_USER.md`). ADR: [ADR-0001](adr/0001-user-identity-without-tenant-fields.md). |
| Q18 | Email uniqueness: case-insensitive unique (`LOWER(email)`) globally, or unique per chain? | **DECIDED by owner 2026-11-17:** system-wide, case-insensitive (`Lower(email)` DB constraint). ADR: [ADR-0002](adr/0002-email-system-wide-case-insensitive-uniqueness.md). |
| Q19 | Environment isolation: how are dev / test / production databases separated (separate Supabase projects vs local Postgres for dev/test)? | **DECIDED by owner 2026-12-11** ([ADR-0016](adr/0016-database-environments-roles-and-tenant-context.md)): development uses Compose PostgreSQL; tests use a disposable database only; CI uses a disposable `postgres:17` service; production is a separate managed instance decided before go-live; no environment shares a database or credential. The guard uses pytest-django's `test_` **prefix** (`TEST["NAME"]`), not a `_test` suffix. |
| Q20 | Should the local-development credential in `docker-compose.yml`/CI be replaced by an environment-variable reference? | **DECIDED by owner 2026-12-11** ([ADR-0016](adr/0016-database-environments-roles-and-tenant-context.md)): Compose uses `${VAR:?}` with no defaults; `.env.example` holds placeholders only; CI sets throwaway values in every job, including the `docker` job; README updated; a test rejects literal secrets. |
| Q21 | Internationalized (non-ASCII) email addresses and IDN domains. Prototype policy **approved by owner 2026-11-17: printable ASCII only**, IDNA/Punycode domains entered explicitly, nothing auto-converted. Revisit with a proper IDNA 2008 library, homograph handling and a display strategy. | **DEFERRED to P9** (policy approved for the prototype only). ADR: [ADR-0003](adr/0003-prototype-email-charset-printable-ascii.md). |
| Q22 | **Freshness gap.** Q5's provisional default ("24h fresh, >72h stale") leaves 24-72h undefined. Which status applies between the thresholds, and is there one threshold or two? The domain `FreshnessPolicy` has no default value until this is decided. | **DECIDED by owner 2026-11-20** ([ADR-0013](adr/0013-p3-freshness-policy-and-data-source.md)): age up to 24 hours is `fresh`, older is `stale`, a missing or invalid `as_of` is `unknown`; one threshold, no fourth state; the 72-hour threshold is not part of the P3 classification. The domain still has no default value: the caller passes the policy |
| Q23 | **Missing sales days.** In a demand history, does a day with no record mean zero units sold or missing data? This changes the average daily consumption. The domain makes no assumption. | **DECIDED by owner 2026-11-19:** a day with no record is zero if the branch reported that day, and unknown (excluded from averages) if it did not ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)). The data model was decided the same day: a `branch_reporting_day` record per branch and business date, with the related rules ([ADR-0009](adr/0009-branch-reporting-day.md)). Extended by owner 2026-11-19: returns are part of the daily sales reporting scope ([ADR-0011](adr/0011-p2-synthetic-data-design-decisions.md)) |
| Q24 | **Inventory unit of measure.** What inventory unit-of-measure model should the system support, including whole packs, individual units, and fractional quantities? Not decided: the domain types currently use `int` for quantities only as a placeholder (`StockObservation.quantity`, `DailyDemand.units`, `CoverageResult.stock_used`, `suggested_reorder_qty`), and neither `int` nor `Decimal` is chosen. **Must be resolved before P5 coverage business logic.** | **DECIDED by owner 2026-11-19:** whole sellable units (integers); pack sizes and fractions deferred to P9. The `int` placeholder is the chosen MVP type ([ADR-0007](adr/0007-p0-business-rules-and-scope.md)) |

## Explicit deferrals (P0 sign-off, owner, 2026-11-20)

These questions, or the parts of them listed here, stay **OPEN**. Recording a deferral does not decide
anything, does not approve any future design or implementation, and adds no default value or business rule.
The decided parts of each question stay decided (see the table above and the ADRs). Rows marked DECIDED
are kept for history and are no longer deferred. The rules for deferrals
are in `docs/IMPLEMENTATION_ROADMAP.md`, section "Phase gates and explicit deferrals".

| Question | Part that is not decided (still OPEN) | Deferred to |
|---|---|---|
| Q6 | Who signs off pharmaceutically, and whether biologics and controlled drugs are excluded (the matching rule is decided) | P6 |
| Q7 | Safety stock (the risk thresholds and the 30-day target are decided) | P5 |
| Q8 | Whether the 28 days are calendar days or reported days, and the minimum reported days for confidence (the 28-day moving average without seasonality is decided) | P5 |
| Q19 | How the development, test and production databases are separated | **DECIDED 2026-12-11** ([ADR-0016](adr/0016-database-environments-roles-and-tenant-context.md)); this deferral is closed |
| Q20 | Whether the local-development credential in `docker-compose.yml` and CI is replaced by an environment-variable reference | **DECIDED 2026-12-11** ([ADR-0016](adr/0016-database-environments-roles-and-tenant-context.md)); this deferral is closed |
| Q16, part 1 | Regulatory and data-protection constraints on user accounts, the audit trail (FR-17) and logging (only the disclaimer is decided) | **DECIDED 2026-12-10** ([ADR-0015](adr/0015-data-protection-audit-and-logging.md)); this deferral is closed |
| Q16, part 2 | Regulatory constraints on suggesting medicine alternatives | P6: to be decided together with Q6, before P6 |
| Q16, part 3 | The privacy and compliance checklist for real data | P9 (already a P9 deliverable) |

Q21 was already deferred to P9 (ADR-0003, prototype policy only).

Dependency check for P2 (2026-11-20): P2 does not depend on Q22 (it does not compute freshness, and the "very old as_of" defect has its own configurable limit), on the open parts of Q6 (the matching rule that the catalog groups follow is decided; the open parts concern suggesting alternatives in P6), on Q7 and Q8 (forecasting, P5), or on Q19 and Q20 (P2 writes files, not a database). This check does not decide any of them.

### Q16: dependency analysis (2026-11-20, agreed by the owner)

The documents name no jurisdiction and no regulator, so this analysis says where Q16 matters, not what the
constraints are. The disclaimer is decided; part 1 (data protection, audit content and logging) is decided
in [ADR-0015](adr/0015-data-protection-audit-and-logging.md). The remaining constraints stay **OPEN** in
parts 2 and 3.

| Phase | Depends on the open part of Q16? | Why |
|---|---|---|
| P2 | No, as long as the data is fully synthetic | Real patient, prescription and dispensing data are out of scope (PROJECT_DISCOVERY.md); product and ingredient names are synthetic (the P2 plan) |
| P3 | No | Only where the disclaimer is shown, which is a UI design point |
| P4 | No (part 1 decided 2026-12-10, [ADR-0015](adr/0015-data-protection-audit-and-logging.md)) | `User` stores only `email` and `full_name` as personal data; audit content, logging, erasure and retention are decided |
| P5, P7 | Practically no | Computation and display on synthetic data |
| P6 | Yes, part 2 | Clinical and safety liability of suggested alternatives (roadmap P6 risks); related to the open parts of Q6 |
| P8 | Yes | The security review is where the compliance of what exists is reviewed |
| P9 | Yes, part 3 | The privacy and compliance checklist is a P9 deliverable |

**Gate for P2:** P2 uses only fully synthetic data: no real patient, prescription, chain, pharmacy or supplier data and
no real drug or active-substance names. If a need for any of them appears, Q16 becomes blocking and P2 stops for the owner's
decision. This analysis does not decide Q16.

A part of a phase that depends on one of these questions is not implemented before the question is decided.
If a question becomes blocking during a phase, the affected part stops and the owner's decision is requested.
