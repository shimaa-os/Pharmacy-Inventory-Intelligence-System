# IMPLEMENTATION_ROADMAP — Pharmacy Inventory Intelligence System

Status: DRAFT — PROVISIONAL. Unreviewed assumptions are not approved decisions (see OPEN_QUESTIONS.md). Phases are small and independently verifiable. No phase starts before the previous acceptance criteria pass and the user approves.

Note on ordering: the brief places the UI prototype (P3) before DB/multi-tenancy (P4). This works only if P3 runs on generator output / fixtures through the API contract; the risk is rework when real tenancy lands. Mitigation: P3 uses the same API shapes and the same RBAC *interface* (stubbed). Confirm order in OPEN_QUESTIONS (Q11).

## Phase gates and explicit deferrals (P0 sign-off)

- The P0 sign-off (2026-11-20) rests on the owner's approval of PROJECT_DISCOVERY.md, including its Out of Scope list, as the baseline for the current scope, and on recording the questions that do not block the next phases as explicit deferrals (OPEN_QUESTIONS.md, section "Explicit deferrals").
- A deferral is not a resolution. The question stays OPEN and visible. A deferral is not an approval of any future design or implementation, and it adds no default value or business rule.
- A part of a phase that depends on a deferred question is not implemented before the question is decided.
- If an open question becomes blocking during a phase, the affected part stops and the owner's decision is requested.
- A question can be deferred safely only after its dependencies on the phases have been checked. Q16's dependency analysis was done on 2026-11-20 (OPEN_QUESTIONS.md): it was deferred in three parts to P4, P6 and P9, and P2 does not depend on it as long as its data stays fully synthetic, which is a gate for P2. Part 1 was decided on 2026-12-10 ([ADR-0015](adr/0015-data-protection-audit-and-logging.md)); parts 2 and 3 stay deferred.
- **P2 signed off by the owner on 2026-11-20.** It was implemented in pull requests #18 to #22; see `docs/design/P2_IMPLEMENTATION_PLAN.md` section 11 and ADR-0012.

---

## P0 — Requirements & Scope Validation
- **Objective:** Agree on scope, roles, rules, thresholds.
- **Deliverables:** Approved PROJECT_DISCOVERY.md, OPEN_QUESTIONS.md answered, decisions D1–D6 recorded (accepted by the owner 2026-11-19, ADR-0008; Q1–Q16, Q23 and Q24 accepted in ADR-0007; Q22 and parts of Q6, Q7, Q8 and Q16 remain OPEN; Q19 and Q20 were decided on 2026-12-11 in [ADR-0016](adr/0016-database-environments-roles-and-tenant-context.md)).
- **Dependencies:** None.
- **Acceptance:** Every blocking question in OPEN_QUESTIONS has an answer or an explicit default; scope "out of scope" list signed off.
- **Status:** **P0 signed off by the owner on 2026-11-20** on the basis of the approval of PROJECT_DISCOVERY.md, including its Out of Scope list, as the baseline for the current scope, and the explicit deferrals recorded in OPEN_QUESTIONS.md. For the open parts of the blocking questions Q5 (through Q22) and Q6, the owner accepted an explicit deferral instead of an explicit default; the wording of the acceptance criterion above is unchanged. The sign-off decides no open question and does not make the remaining assumptions decisions; PROJECT_DISCOVERY.md and this roadmap keep their DRAFT label. The P0 sign-off covers the scope; the P1 sign-off (2026-11-20) covers ARCHITECTURE_PROPOSAL.md, DATABASE_DESIGN.md and the test strategy.
- **Risks:** Unanswered domain rules (alternative criteria, thresholds) → guessed logic. Mitigation: label defaults as configurable.

## P1 — Domain Model & Architecture
- **Objective:** Freeze the domain vocabulary, module boundaries, and project skeleton plan.
- **Deliverables:** Approved ARCHITECTURE_PROPOSAL.md and DATABASE_DESIGN.md; ADRs for explicitly accepted decisions only (ADR-0001 to ADR-0006 written in Step 5; ADR-0007 to ADR-0011 record the owner's 2026-11-19 decisions); repo structure + CI/test conventions (docs, then a minimal skeleton).
- **Dependencies:** P0.
- **Acceptance:** Reviewer can trace each FR to a module and a table; pure-domain layer interfaces defined; test strategy approved.
- **Status:** **P1 signed off by the owner on 2026-11-20** (ARCHITECTURE_PROPOSAL.md, DATABASE_DESIGN.md and the test strategy). FR traceability is in ARCHITECTURE_PROPOSAL.md section 12. Scope of the sign-off: it approves the baseline design. Items marked proposal, assumption or OPEN at that time (for example the default `pending` status of an alternative and open questions), and table and field names, stay proposals until decided; P4 decides the schema. The permission matrix, then an assumption, and FR-17, then unassigned, were decided on 2026-12-10 ([ADR-0014](adr/0014-permission-matrix-and-membership-rules.md)). PROJECT_DISCOVERY.md and this roadmap remain drafts; P2 starts only with the owner's explicit approval.
- **Risks:** Over-design. Mitigation: only entities needed by P2–P7.

## P2 — Synthetic Data Generator
- **Objective:** Reproducible realistic data with deliberate quality problems.
- **Deliverables:** Generator (seeded; size-parameterized with no hard-coded dataset sizes; streaming output; ADR-0010) producing chains, branches, products, ingredients, suppliers, snapshots, transactions, branch reporting days (Q23, ADR-0009); defect injector (including sales without a reporting record, Q23); data-quality report; golden fixtures. Size profiles: a small seeded test fixture and the full demo set (Q9: 3 chains, 10–30 branches each, ~2,000 products per chain, 6 months of daily transactions), plus a configurable NFR-08 scale profile, which the generator accepts but does not generate by default; its full parameters (chains, history length, products per chain or in total) are set when the NFR-08 figures are confirmed (P8). Design (ADR-0011): tier-based assortment as logical output, fixed for the period; daily aggregated `sale` and separate `return` transactions; daily inventory simulation (opening-stock `adjustment` per assortment pair, receipts, sales capped by available stock with partial sales allowed, returns with `returned_units` and `restocked_units`); lost demand in a ground-truth sidecar, not in the ledger; `occurred_at` anchored at 12:00 `Africa/Cairo` and `recorded_at` after the end of the business day; explicit inclusive `period_start`, `period_end` and `reference_time`. Approved date profiles: fixture 2026-04-01 to 2026-04-30, demo 2026-05-01 to 2026-10-31. The default restockable share of returns is 0.70 (a configurable synthetic-data parameter, not a claim about real pharmacies); the other simulation parameters are configurable defaults proposed in the P2 plan, not business rules.
- **Dependencies:** P1.
- **Gate (Q16):** P2 uses only fully synthetic data: no real patient, prescription, chain, pharmacy or supplier data and no real drug or active-substance names. If that changes, Q16 becomes blocking and P2 stops for the owner's decision.
- **Acceptance:** Same seed and configuration ⇒ identical output; parameterization and streaming are tested at a small size, without generating the full scale profile; each defect type from DATABASE_DESIGN §5 is present at configured rates; a reported zero-sales day, a day with no report, and sales without a reporting record can be told apart in the output, verified by a test (Q23); sales without a reporting record is an explicit defect type with a configured injection rate, appears in the P2 output as a Data Quality Issue tied to `branch_id` and `business_date` (without assuming a reporting record exists for that date), and a test verifies it is detected; this is the P2 output representation only, not a schema or permanent-storage decision (permanent storage of defects is designed in P4); per ADR-0011, `EndingStock = OpeningStock + Receipts + RestockedUnits - SoldUnits` reconciles for every pair, `0 <= restocked_units <= returned_units`, net demand is sold minus returned units, observed sales never exceed available stock and lost demand appears only in the sidecar, every transaction belongs to an assortment pair unless injected as a defect, a sale or return without a `branch_reporting_day` is detected (the defect injector injects sales only, not returns), `business_date` is derived correctly from the 12:00 `Africa/Cairo` anchor (including 2026-04-24 and 2026-10-29) with `recorded_at` after the end of the day, the period is inclusive and no system clock is used, the simulation does not use the system's own replenishment policy, output is identical on Windows and Linux, and tests are database-free; ≥2 chains generated; report counts defects; unit tests pass.
- **Status:** **P2 signed off by the owner on 2026-11-20.** The four batches were merged as pull requests #18 to #21 and the acceptance tests of the closing review as #22. The evidence for the acceptance criteria of the P2 plan is in `docs/design/P2_IMPLEMENTATION_PLAN.md` section 11.2, and the decisions taken during the implementation are in ADR-0012. The items deferred from P2 stay open as recorded in ADR-0012 ("Still OPEN or deferred"). Seasonality and trend in the synthetic demand are not implemented and are deferred to P5 by the owner (2026-11-20); stockouts are included.
- **Risks:** Unrealistic demand patterns hide forecasting issues → include stockouts; seasonality and trend are not part of P2 and are deferred to P5 by the owner (2026-11-20, ADR-0012 decision 14); document generator assumptions as synthetic only.

## P3 — Basic UI Prototype
- **Objective:** Make the idea tangible and validate screens early.
- **Deliverables:** Next.js (TypeScript) app: login (stub), branch/product list, stock view with freshness badges, empty/error states; API client types from OpenAPI.
- **Dependencies:** P2 (data), API contract from P1.
- **Decisions (ADR-0013, 2026-11-20):** the freshness rule (Q22) is implemented in P3 (`assess_freshness`); the API is read-only and backed by the P2 fixture CSV files through a replaceable adapter (no product or inventory models before P4); the server chooses the evaluation time; login is a real Django session with one development user. The plan is `docs/design/P3_IMPLEMENTATION_PLAN.md` (draft).
- **Carried over from P2 (owner, 2026-11-20):** verify that `Africa/Cairo` is available in the Docker image, as an environment/runtime verification item (ADR-0012).
- **Acceptance:** Stale/unknown data is visibly distinguished from fresh; no business logic in UI; basic Playwright smoke test passes.
- **Status:** **P3 signed off by the owner on 2026-12-10.** It was implemented in pull requests #30 (batches A+B, merge `1e7c190`), #31 (batch C, merge `179e173`), #32 (batch D, merge `d6724ee`) and #33 (follow-up, merge `cbb49ec`). Evidence: backend suite **971 passed** with the PostgreSQL constraint tests executed, frontend unit tests **54 passed**, Playwright smoke test **5 passed**; the CI jobs `backend`, `frontend`, `smoke` and `docker` are green. Known gaps and deferred items carried into P4 are recorded in `docs/design/P3_IMPLEMENTATION_PLAN.md` section 10, in ADR-0013 ("Consequences") and in the explicit deferrals of `docs/OPEN_QUESTIONS.md` (Q16 part 1, Q19, Q20). Of those, Q16 part 1 was decided on 2026-12-10 (ADR-0015) and Q19/Q20 on 2026-12-11 (ADR-0016); the sign-off changes no P4 decision.
- **Risks:** UI built on fake auth/tenancy → rework in P4. Mitigation: keep API contract and permission shape stable.

## P4 — Database & Multi-tenancy
- **Objective:** Real PostgreSQL schema, tenant isolation, auth, RBAC, and the role/connection split exercised by the same paths in development and CI.
- **Deliverables:** Migrations (including `branch_reporting_day` with `UNIQUE(branch_id, business_date)` and a non-null `chain_id` matching the branch; Q23); the decisions of [ADR-0017](adr/0017-p4-schema-shape-and-deferrals.md) (P2 public codes with UUID internal keys, full return CHECK, P2-identity data-quality issues, current assortment with `chain_id`, P5–P7 table deferrals); the decisions of [ADR-0016](adr/0016-database-environments-roles-and-tenant-context.md) (`pharmacy_owner`/`pharmacy_app`, `DATABASE_URL`/`DATABASE_ADMIN_URL`, versioned provisioning, request-wide transaction with `app.current_user` then `app.current_chain`, `ENABLE` + `FORCE` RLS, audit insert checks, admin off outside `DEBUG`, audited platform commands, seed-loader guard); tenant-scoped managers, auth + roles, RLS (required in P4, D2, ADR-0008), Docker Compose (Postgres), seed loader (loads a branch before its reporting days); the data-protection rules of ADR-0015: audit diffs with user ids only (no personal data), logging without emails, full names, passwords, session ids, CSRF tokens or authentication request bodies, erasure by anonymization, and retention periods read from settings (the 90-day log and chain-lifetime audit defaults are ASSUMPTION).
- **Dependencies:** P1, P2.
- **Decided:** Q16 part 1 in [ADR-0015](adr/0015-data-protection-audit-and-logging.md) (2026-12-10); Q19, Q20 and the role/tenant-context model in [ADR-0016](adr/0016-database-environments-roles-and-tenant-context.md) (2026-12-11); the schema shape and deferrals in [ADR-0017](adr/0017-p4-schema-shape-and-deferrals.md) (2026-12-11). The plan is `docs/design/P4_IMPLEMENTATION_PLAN.md` (eight batches, 0–7; revised 2026-12-11).
- **Acceptance:** **Cross-tenant leakage test suite passes for every endpoint**, including auth endpoints, the admin path and the seed loader; P4's own endpoints have an allowed and a denied request per role, and the full ADR-0014 permission map is unit-tested (P5/P6 add endpoint tests for their actions when those endpoints exist); unscoped queries only in an allow-listed place; the app role is not the owner, cannot bypass RLS, and every tenant table has `ENABLE` + `FORCE` RLS with `USING` and `WITH CHECK`; an extended checker proves the P4 database tests executed.
- **Risks:** Tenant leakage via ORM bypass, raw SQL, admin, or background jobs; a pooled connection leaking a chain; role/grant drift on a new table. Mitigation: lint/grep rule, tests, RLS as second layer, request transaction and reuse test, grants/RLS in the same migration batch.
- **Status:** Design decisions accepted 2026-12-11 (ADR-0016, ADR-0017). The P4 plan was approved by the owner on 2026-12-11 (merge of PR #37); **implementation starts with Batch 0**.

## P5 — Stock Forecasting
- **Objective:** Detect stock-out risk and estimate coverage and reorder qty.
- **Deliverables:** Pure domain module (freshness is implemented in P3, ADR-0013, and reused here; consumption from reported days only (Q23) and net of returns (Q12, ADR-0011), days of cover, risk level, reorder suggestion); open for P5: how the Q8 28-day window counts days, the minimum reported days for confidence, negative net daily demand (returns exceeding sales) and stockout-censored demand (ADR-0011); service + job; `forecast_result` storage; explanation output; baseline method (e.g. moving average) documented.
- **Dependencies:** P2, P4.
- **Carried over from P2 (owner, 2026-11-20):** cross-platform (Windows and Linux) verification of the demo profile output; P2 verified the fixture profile only (ADR-0012).
- **Acceptance:** Golden-dataset tests; stale/unknown stock ⇒ low confidence and never "confirmed"; zero/sparse history handled; outliers and duplicates handled per documented rule; results reproducible.
- **Risks:** Over-fitting on synthetic data; false confidence. Mitigation: simple baseline first, backtest harness, show confidence. ML deferred.

## P6 — Medication Alternative Matching
- **Objective:** Suggest candidate alternatives with transparent criteria.
- **Deliverables:** Matching domain module (ingredient, strength, form, route); suggestion records; pharmacist review workflow (approve/reject, audit); UI review queue.
- **Dependencies:** P4 (roles), catalog data; criteria approved (Q6).
- **Deferred question (Q16, part 2):** the regulatory constraints on suggesting alternatives are decided together with the open parts of Q6, before P6.
- **Acceptance:** Only products matching approved criteria are suggested; every suggestion shows match reasons and differences; status starts `pending`; only pharmacist role can approve; no auto-substitution anywhere.
- **Risks:** Clinical/safety liability from wrong matches. Mitigation: conservative criteria, mandatory human review, explicit "decision support only" disclaimer, domain expert sign-off.

## P7 — Dashboard & Alerts
- **Objective:** Surface risks to the right people.
- **Deliverables:** Risk dashboard by chain/branch, drill-down, alert rules (stock-out risk, stale data, data quality), acknowledgement, data-freshness indicators.
- **Dependencies:** P5, P6.
- **Acceptance:** Alerts reproducible from data; a branch that stops reporting (derived from `branch_reporting_day`, Q23) raises a stale-data alert; users see only their scope; Playwright E2E for key flows.
- **Risks:** Alert fatigue. Mitigation: thresholds configurable, severity levels, dedup.

## P8 — Testing, Security & Quality
- **Objective:** Harden the prototype.
- **Deliverables:** Coverage report, security review (auth, RBAC, tenant isolation, OWASP basics, dependency scan), performance check on the NFR-08 scale profile (ADR-0010; the measurable response-time target is defined here), logging, README/runbook.
- **Dependencies:** P3–P7.
- **Acceptance:** Agreed coverage on domain modules; zero known cross-tenant leaks; no secrets in repo; documented limitations; CI green.
- **Risks:** Late discovery of structural issues → mitigated by tests starting in P2.

## P9 — Future Real-Data Integration
- **Objective:** Prepare (not build) the path to real data.
- **Deliverables:** Import-adapter design (file/CSV/DB/API), data-contract spec incl. timestamps/units, mapping & reconciliation approach, batch/expiry design extension, privacy/compliance checklist, ML forecasting evaluation plan.
- **Dependencies:** P8 + real source information from stakeholders.
- **Deferred question (Q16, part 3):** the privacy and compliance checklist for real data.
- **Acceptance:** Approved integration design; no assumption of external APIs; batch/expiry migration plan reviewed.
- **Risks:** Real data far dirtier/different than synthetic; legal/regulatory constraints. Mitigation: adapter + validation layer, staging imports. Cross-border hosting: any deployment that stores real personal data outside Egypt requires the PDPC cross-border permit; OPEN until deployment planning, does not block P4 ([ADR-0015](adr/0015-data-protection-audit-and-logging.md)).

---

## Proposed first implementation task (after approval)
**P1-A:** Create the project skeleton (Django project with empty apps `tenancy`, `accounts`, `catalog`, `inventory`, `forecasting`, `alternatives`, `alerts`, `datagen`; pytest config; Docker Compose with Postgres; CI running an empty test suite) plus the pure-domain package layout. No features. Acceptance: `pytest` passes, `docker compose up` brings up DB + API health endpoint.
**Status of P1-A acceptance:** met. CI runs `ruff check`, `ruff format --check`, `manage.py check` and the full test suite on a disposable PostgreSQL 17 service on every pull request, including the DB-backed health test (`test_health_ok_and_public`) and the PostgreSQL constraint tests. The `docker compose up` criterion was verified on 2026-11-18 on one machine (see README: the image builds, the database is healthy, `migrate` runs, `/api/v1/health/` returns 200 and the data survives `docker compose down`).
