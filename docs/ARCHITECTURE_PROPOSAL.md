# ARCHITECTURE_PROPOSAL — Pharmacy Inventory Intelligence System

Status: DRAFT — PROVISIONAL. Unreviewed assumptions are not approved decisions (see OPEN_QUESTIONS.md).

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
               │ HTTPS · JSON · JWT/session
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
│ tenant_id on every row (+RLS)│      │ management command)  │
└──────────────────────────────┘      └──────────────────────┘
```

No message broker, no microservices, no separate ML service in the MVP.
Background jobs (recomputing forecasts) start as a management command / scheduled task; a worker (e.g. Celery/RQ) is added only if needed **[DECISION D5]**.

---

## 3. Responsibilities

| Layer | Owns | Must NOT |
|---|---|---|
| Frontend (Next.js) | Rendering, forms, client-side validation, navigation, display of freshness/confidence badges | Compute coverage/forecast, enforce permissions as the only line of defense |
| Backend API | AuthN/AuthZ, validation, orchestration, all business logic, tenant enforcement | Trust tenant/chain IDs sent by the client |
| Database | Persistence, integrity constraints, indexes, (optional) RLS | Contain business logic beyond constraints |
| Generator | Produce reproducible synthetic data + defect injection | Be imported by production code paths |

---

## 4. Modules and Boundaries (Django apps)

| Module | Responsibility | Depends on |
|---|---|---|
| `tenancy` | Chain, Branch, tenant context, scoped managers | — |
| `accounts` | User, Role/Membership, auth, permissions | tenancy |
| `catalog` | Product, ActiveIngredient, Supplier | tenancy |
| `inventory` | Snapshot, Transaction ledger, freshness | catalog, tenancy |
| `forecasting` | Consumption, coverage, reorder suggestion | inventory (via interface) |
| `alternatives` | Matching + suggestion + review workflow | catalog, inventory |
| `alerts` | Rules → Alert records, acknowledgement | forecasting, inventory |
| `datagen` | Synthetic generator + defect injector | all (dev only) |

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

1. **Ingest:** generator (later: real import) → `inventory.transactions` + `snapshots` with timestamps.
2. **Freshness:** service marks each snapshot `fresh/stale/unknown` from `as_of` vs. threshold.
3. **Forecast:** job reads sale transactions → consumption rate → coverage + reorder suggestion; stores `ForecastResult` with input window and parameters. Stale snapshots yield `confidence = low` and are labelled estimates.
4. **Alerts:** rules over forecast + freshness create/resolve `Alert`s.
5. **Alternatives:** for at-risk products, matcher proposes candidates → `pending` suggestions → pharmacist approves/rejects (audited).
6. **UI:** Next.js calls API; shows risk, confidence, reasons, review queue.

---

## 7. Multi-Tenancy Strategy — isolating pharmacy chains

**Proposal [DECISION D1]: shared database, shared schema, `chain_id` on every tenant-owned row**, enforced in three layers:

1. **Application layer (primary):** a tenant-aware base model and manager. Every query goes through `Model.objects` scoped by the current request's chain; unscoped access requires an explicit, greppable `unscoped()` call used only by admin/ops code. Tenant is set from the authenticated user in middleware, not from client input.
2. **Database layer (defense in depth):** composite foreign keys including `chain_id` where practical (a branch row can't reference another chain's product), plus **PostgreSQL Row-Level Security** keyed on a per-request `SET app.current_chain` — recommended, can be deferred to P4/P8 if it slows the MVP **[DECISION D2]**.
3. **Test layer (mandatory):** automated tests create two chains, then assert that for every endpoint, user A never reads/writes chain B data (including by guessing IDs). These tests run in CI from P4 onward.

Alternatives considered (not recommended for MVP): schema-per-tenant (migration/ops overhead) and database-per-tenant (cost, complexity). Revisit only if a customer demands physical isolation.

---

## 8. Authentication and RBAC

- **Auth:** Django-managed users. Session cookie or JWT (short-lived access + refresh) — **[DECISION D3, accepted 2026-11-19: session cookie, ADR-0008]**; Next.js talks to the API via httpOnly cookies to limit token theft.
  **Interim policy (audit F3):** DRF uses `SessionAuthentication` only (Basic authentication is not enabled), the browsable API renders only when `DEBUG` is true, and the public health endpoint disables authentication. It is consistent with the accepted D3 (session cookie).
- **Supabase:** used as **managed PostgreSQL only**, not as the auth provider, to keep one source of truth for users/roles and avoid duplicating RBAC between Supabase Auth/RLS and Django **[DECISION D4]**. (Using Supabase Auth + RLS as the primary mechanism is possible, but it moves authorization into SQL policies and splits logic across two systems.)
- **RBAC:** `Membership(user, chain, branch?, role)`. DRF permission classes check role + scope on every view; object-level checks confirm the object's `chain_id` matches the user's.
- Role matrix is in PROJECT_DISCOVERY.md §3 (needs approval).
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

---

## 10. Deployment (prototype)

Docker Compose: `db` (Postgres), `api` (Django), `web` (Next.js). Same compose runs locally and in CI. Supabase swap = change the DB connection string.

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

D1-D6 were accepted by the owner on 2026-11-19 and are recorded in ADR-0008 (an ADR is written only after the owner explicitly accepts a decision, see `docs/adr/README.md`). Accepted decisions so far: ADR-0001 to ADR-0008.
