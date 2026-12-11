# ARCHITECTURE_PROPOSAL — Pharmacy Inventory Intelligence System

Status: APPROVED as the P1 baseline design (P1 sign-off by the owner, 2026-11-20). Items marked proposal, assumption or OPEN, and table and field names, stay proposals until decided (P4 decides the schema); open questions stay recorded in OPEN_QUESTIONS.md. The permission matrix of PROJECT_DISCOVERY.md section 3 was decided on 2026-12-10 in [ADR-0014](adr/0014-permission-matrix-and-membership-rules.md), and FR-17 is assigned to a dedicated `audit` app (section 12).

Stack (as given, not compared): **Python + Django REST Framework**, **PostgreSQL** (Supabase considered), **Next.js + TypeScript**.

---

## 1. Why this stack fits (not a comparison)

| Concern | How Django/DRF covers it |
|---|---|
| Maintainability | Mature conventions, migrations, ORM, admin; one codebase for API + domain logic |
| Forecasting / data processing | Python ecosystem (pandas/NumPy/statsmodels) in the service layer; the pure `domain/` package is stdlib-only (ADR-0005), and adding a library there needs explicit owner approval |
| Future ML | scikit-learn / similar plug into the same Python process or a worker later; no re-platforming |
| Dev complexity | Auth, permissions, serializers, admin, test tooling are built in — small MVP team |
| Testing | pytest + pytest-django; domain logic testable without DB or HTTP |
| Scalability | Stateless app servers behind a load balancer; Postgres scales vertically first; heavy computations move to background jobs when needed |

Known cost to manage: Django's ORM is easy to misuse for tenant leakage → mitigated by §7.

---

## 2. High-Level Architecture

```
┌──────────────────────────────┐
│  Next.js + TypeScript (UI)   │  Presentation only. No business rules.
│  Dashboard · Alerts · Review │
└──────────────┬───────────────┘
               │ HTTPS · JSON · session cookie (D3)
┌──────────────▼───────────────────────────────────────┐
│ Django + DRF  (one deployable "modular monolith")    │
│                                                      │
│  API layer (DRF views/serializers, permissions)      │  thin
│        │                                             │
│  Application/services layer (use cases, transactions)│
│        │                                             │
│  Domain layer (pure Python: freshness, coverage,     │  no Django imports
│                forecast, alternative matching)       │
│        │                                             │
│  Persistence (Django ORM, tenant-scoped managers)    │
└──────────────┬───────────────────────────────────────┘
               │
┌──────────────▼───────────────┐      ┌──────────────────────┐
│ PostgreSQL                   │      │ Synthetic Data       │
│ (local Docker / Supabase)    │◄─────│ Generator (CLI,      │
│ chain_id on every row (+RLS) │      │ management command)  │
└──────────────────────────────┘      └──────────────────────┘
```

No message broker, no microservices, no separate ML service in the MVP.
Background jobs (recomputing forecasts) start as a management command / scheduled task; a worker (e.g. Celery/RQ) is added only if needed **[DECISION D5, accepted 2026-11-19, ADR-0008]**.

---

## 3. Responsibilities

| Layer | Owns | Must NOT |
|---|---|---|
| Frontend (Next.js) | Rendering, forms, client-side validation, navigation, display of freshness/confidence badges | Compute coverage/forecast, enforce permissions as the only line of defense |
| Backend API | AuthN/AuthZ, validation, orchestration, all business logic, tenant enforcement | Trust tenant/chain IDs sent by the client |
| Database | Persistence, integrity constraints, indexes, RLS (D2, added in P4) | Contain business logic beyond constraints |
| Generator | Produce reproducible synthetic data + defect injection | Be imported by production code paths |

---

## 4. Modules and Boundaries (Django apps)

| Module | Responsibility | Depends on |
|---|---|---|
| `tenancy` | Chain, Branch, tenant context, scoped managers | — |
| `accounts` | User, Role/Membership, auth, permissions | tenancy |
| `audit` | Append-only audit log (FR-17): actor, action, object, diff; same-transaction writes | accounts, tenancy |
| `catalog` | Product, ActiveIngredient, Supplier | tenancy |
| `inventory` | Snapshot, Transaction ledger, freshness | catalog, tenancy |
| `forecasting` | Consumption, coverage, reorder suggestion | inventory (via interface) |
| `alternatives` | Matching + suggestion + review workflow | catalog, inventory |
| `alerts` | Rules → Alert records, acknowledgement | forecasting, inventory |
| `datagen` | Synthetic generator + defect injector | none: standard library only (`docs/design/P2_IMPLEMENTATION_PLAN.md`); its output is loaded by P4 (dev only) |

Rules: modules talk through service functions, not by reaching into each other's models freely. `forecasting` and `alternatives` **domain code is pure Python** (plain dataclasses in, results out) so it can be tested and later replaced by ML without touching the API.

---

## 5. API Design Approach

- REST + JSON, versioned under `/api/v1/`.
- Resource-oriented: `/branches`, `/products`, `/inventory/snapshots`, `/inventory/transactions`, `/coverage`, `/alerts`, `/alternatives/suggestions`.
- Tenant is **derived from the authenticated user**, never from URL or body.
- Every response that contains stock numbers includes `as_of` and `freshness` (`fresh|stale|unknown`).
- Computed results (`coverage`, `suggestions`) include an `explanation` (inputs + rule applied).
- Pagination, filtering, and consistent error format; OpenAPI schema generated (drf-spectacular) and used to generate TypeScript types for Next.js.
- Read-heavy dashboard endpoints return pre-aggregated data rather than raw ledgers.

---

## 6. Data Flow

1. **Ingest:** generator files (P2; later: real import) → P4 loader → `inventory.transactions` + `snapshots` with timestamps.
2. **Freshness:** service marks each snapshot `fresh/stale/unknown` from `as_of` vs. threshold.
3. **Forecast:** job reads sale transactions → consumption rate → coverage + reorder suggestion; stores `ForecastResult` with input window and parameters. Stale snapshots yield `confidence = low` and are labelled estimates.
4. **Alerts:** rules over forecast + freshness create/resolve `Alert`s.
5. **Alternatives:** for at-risk products, matcher proposes candidates → `pending` suggestions → pharmacist approves/rejects (audited).
6. **UI:** Next.js calls API; shows risk, confidence, reasons, review queue.

---

## 7. Multi-Tenancy Strategy — isolating pharmacy chains

**[DECISION D1, accepted 2026-11-19, ADR-0008]: shared database, shared schema, `chain_id` on every tenant-owned row**, enforced in three layers:

1. **Application layer (primary):** a tenant-aware base model and manager. Every query goes through `Model.objects` scoped by the current request's chain; unscoped access requires an explicit, greppable `unscoped()` call used only by admin/ops code. Tenant is set from the authenticated user in middleware, not from client input. The middleware opens one request-wide `transaction.atomic()` and sets `app.current_user` **before** reading the membership, then `app.current_chain` with `set_config(..., true)`; no membership or no setting means zero rows. The public API resolves the P2 business codes inside the current chain; another chain's object is a 404 (ADR-0017 a).
2. **Database layer (defense in depth):** composite foreign keys including `chain_id` where practical (a branch row can't reference another chain's product), plus **PostgreSQL Row-Level Security** keyed on the per-request `app.current_chain`, with `ENABLE` and `FORCE ROW LEVEL SECURITY`, `USING` and `WITH CHECK` on every tenant table — **[DECISION D2, accepted 2026-11-19: added in P4, ADR-0008; mechanism decided 2026-12-11 in ADR-0016 d]**. The runtime role is `pharmacy_app` (`NOSUPERUSER`, `NOBYPASSRLS`, owns nothing); `pharmacy_owner` owns the schema and is never the API role. `DATABASE_URL` and `DATABASE_ADMIN_URL` are separate (ADR-0016 c).
3. **Test layer (mandatory):** automated tests create two chains, then assert that for every endpoint, user A never reads/writes chain B data (including by guessing IDs). These tests run in CI from P4 onward.

Alternatives considered (not recommended for MVP): schema-per-tenant (migration/ops overhead) and database-per-tenant (cost, complexity). Revisit only if a customer demands physical isolation.

---

## 8. Authentication and RBAC

- **Auth:** Django-managed users. Session cookie or JWT (short-lived access + refresh) — **[DECISION D3, accepted 2026-11-19: session cookie, ADR-0008]**; Next.js talks to the API via httpOnly cookies to limit token theft.
  **Interim policy (audit F3):** DRF uses `SessionAuthentication` only (Basic authentication is not enabled), the browsable API renders only when `DEBUG` is true, and the public health endpoint disables authentication. It is consistent with the accepted D3 (session cookie).
- **Supabase:** used as **managed PostgreSQL only**, not as the auth provider, to keep one source of truth for users/roles and avoid duplicating RBAC between Supabase Auth/RLS and Django **[DECISION D4, accepted 2026-11-19, ADR-0008]**. (Using Supabase Auth + RLS as the primary mechanism is possible, but it moves authorization into SQL policies and splits logic across two systems.)
- **RBAC:** `Membership(user, chain, branch?, role)`. DRF permission classes check role + scope on every view; object-level checks confirm the object's `chain_id` matches the user's.
- Roles: the five tenant roles are decided (Q2, ADR-0007), and only the Pharmacist approves or rejects alternatives. The permission matrix is decided in [ADR-0014](adr/0014-permission-matrix-and-membership-rules.md) (2026-12-10), replacing the assumption of PROJECT_DISCOVERY.md §3. `Membership` is unique on `(user, chain, branch, role)` with `nulls_distinct=False`, so one user may hold several roles in the same branch; `branch_manager` and `pharmacist` need a non-null branch, while `chain_admin`, `purchasing_manager` and `analyst` need a null branch. The role and branch scope are database CHECKs, and a composite FK rejects a branch from another chain (ADR-0017 f). Nobody may create, change or deactivate their own memberships, and the last active `chain_admin` of a chain cannot be deactivated or demoted; membership changes lock the chain row with `SELECT ... FOR UPDATE` (ADR-0017 f). Users are deactivated, never deleted. Platform admin is a staff flag that never bypasses tenant resolution; Django admin is mounted only when `DEBUG`, `User`/`Group` are unregistered, and platform writes are audited commands (ADR-0016 f).
- Defaults: deny by default, password hashing via Django defaults, rate limiting on login, secrets from environment.

---

## 9. Testing Strategy (designed in from P1)

| Level | Target |
|---|---|
| Unit | Pure domain: freshness, coverage, forecast, matching (no DB) |
| Integration | Services + ORM, tenant-scoping, constraints |
| API | DRF endpoints, permissions per role, **cross-tenant leakage tests** |
| Data-quality | Generator produces expected defects; system flags them |
| E2E (Playwright) | Key flows: login, risk dashboard, alternative review |
| Golden datasets | Fixed seed → fixed expected forecasts (regression) |

The test strategy of this section was approved by the owner on 2026-11-20 as part of the P1 sign-off.

Current practice: database-free unit tests by default; PostgreSQL constraint tests gated by `RUN_DB_CONSTRAINT_TESTS` and run on a disposable PostgreSQL 17 service in CI, where a checker fails the run if any of them was skipped; for the P2 generator, golden SHA-256 values stored in the repository (`docs/design/P2_IMPLEMENTATION_PLAN.md`).

P4 extends the checker to the RLS, grant, audit, membership-race, loader and provisioning tests (ADR-0016 c; each batch adds its executed tests in the same commit). The suite runs as `pharmacy_app` for tenant tests and as `pharmacy_owner` only for migrations, the loader and platform commands, so the role split is exercised, not simulated with `SET ROLE`.

---

## 10. Deployment (prototype)

Docker Compose (local development only): `db` (PostgreSQL), `api` (Django) and `web` (Next.js); `web` proxies `/api/*` to `api` inside the compose network. Compose reads `POSTGRES_PASSWORD`, `DJANGO_SECRET_KEY` and `DATABASE_URL` with `${VAR:?}` and no defaults (ADR-0016 b); `.env.example` holds placeholders only. The API uses `DATABASE_URL` (`pharmacy_app`); migrations, the loader and platform commands use `DATABASE_ADMIN_URL` (`pharmacy_owner`) (ADR-0016 c). CI does not use compose: it runs a disposable `postgres:17` service with throwaway values, provisions both roles, and its `docker` job builds both images and renders the compose file with the required variables. Supabase swap = change the connection strings (D4), after the production isolation decision that Q19 requires before go-live.

---

## 11. Decisions requiring approval

| ID | Decision | My recommendation | Status |
|---|---|---|---|
| D1 | Tenancy model | Shared schema + `chain_id` | ACCEPTED 2026-11-19 (ADR-0008) |
| D2 | PostgreSQL RLS | Add in P4 (defense in depth) | ACCEPTED 2026-11-19 (ADR-0008) |
| D3 | Session vs JWT | httpOnly session cookie | ACCEPTED 2026-11-19 (ADR-0008); the interim `SessionAuthentication`-only setup from audit F3 already matches it |
| D4 | Supabase role | Managed Postgres only; Django owns auth | ACCEPTED 2026-11-19 (ADR-0008) |
| D5 | Background jobs | Management command first; worker only if needed | ACCEPTED 2026-11-19 (ADR-0008) |
| D6 | Snapshot storage | Stored snapshot (with `as_of`) plus ledger | ACCEPTED 2026-11-19 (ADR-0008) |

D1-D6 were accepted by the owner on 2026-11-19 and are recorded in ADR-0008 (an ADR is written only after the owner explicitly accepts a decision, see `docs/adr/README.md`). Accepted decisions so far: ADR-0001 to ADR-0017, including ADR-0016 (database environments, roles and tenant context) and ADR-0017 (P4 schema shape and deferrals).

---

## 12. Requirement traceability (FR → module → table)

Modules are the Django apps of section 4; tables are those of `docs/DATABASE_DESIGN.md` section 2. P2
produces files, not tables (ADR-0011); P4 loads them.

| FR | Requirement (short) | Module | Tables | Pure domain | Phase |
|---|---|---|---|---|---|
| FR-01 | Multiple chains, strict isolation | `tenancy` (all modules scope by chain) | `chain`; `chain_id` on every tenant-owned table; RLS (D2) | — | P4 |
| FR-02 | Branches per chain | `tenancy` | `branch` | — | P4 |
| FR-03 | Catalog with ingredient, strength, form, route | `catalog` | `product`, `active_ingredient`, `product_ingredient` | `domain/matching.py` (product profile) | P2 data, P4 |
| FR-04 | Append-only ledger | `inventory` | `inventory_transaction` | — | P2 data, P4 |
| FR-05 | Latest snapshot with `as_of` | `inventory` | `inventory_snapshot` | `domain/freshness.py` (stock observation) | P2 data, P4 |
| FR-06 | Freshness `fresh` / `stale` / `unknown` | `inventory` | `inventory_snapshot.freshness_status`; thresholds in `chain.settings` | `domain/freshness.py` | P3 (Q22 decided, ADR-0013) |
| FR-07 | Average daily consumption | `forecasting` | `inventory_transaction`, `branch_reporting_day` → `forecast_result` | `domain/coverage.py` | P5 |
| FR-08 | Days of cover | `forecasting` | `forecast_result.days_of_cover` | `domain/coverage.py` | P5 |
| FR-09 | Stock-out risk, configurable thresholds | `forecasting` | `forecast_result.risk_level`; `chain.settings` (Q7) | `domain/coverage.py` | P5 |
| FR-10 | Replenishment quantity | `forecasting` | `forecast_result.suggested_reorder_qty`; `product_supplier.lead_time_days` | `domain/coverage.py` | P5 (safety stock open, Q7) |
| FR-11 | Alternatives with match reasons | `alternatives` | `alternative_suggestion` (`match_criteria`, `differences`) | `domain/matching.py` | P6 |
| FR-12 | Review status and reviewer | `alternatives` | `alternative_suggestion` (`status`, `reviewed_by`, `reviewed_at`) | — | P6 |
| FR-13 | Risk dashboard with confidence | `forecasting`, `alerts` (read endpoints); UI | `forecast_result`, `inventory_snapshot`, `alert` | — | P3, P7 |
| FR-14 | Alerts with acknowledgement | `alerts` | `alert` | — | P7 |
| FR-15 | Role-based access control | `accounts` | `user`, `membership` | — | P4 |
| FR-16 | Synthetic data generator with defects | `datagen` | none in P2 (CSV output, ADR-0011); loaded in P4 | — | P2 |
| FR-17 | Audit trail of approvals and key changes | `audit` | `audit_log` | — | P4, P6 |
