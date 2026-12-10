# P4 — Database & Multi-tenancy: Implementation Plan

> **For agentic workers:** use `superpowers:subagent-driven-development` or
> `superpowers:executing-plans` to implement this plan batch by batch. Steps use checkbox (`- [ ]`)
> syntax. No batch starts before the previous batch's acceptance tests pass and the owner approves.

**Goal:** Replace the P3 file-backed read API with a real PostgreSQL schema, tenant isolation
(application scoping + RLS), session auth and the five-role RBAC matrix, loaded from the P2 generator.

**Architecture:** Shared schema, `chain_id` on every tenant-owned row (D1, ADR-0008). Three isolation
layers: tenant-scoped managers (primary), PostgreSQL RLS with a separate application role (defence in
depth), and a cross-tenant leakage suite for every endpoint. The P3 adapter boundary is kept: only
`apps/inventory/repository.py` is replaced by an ORM repository, so services, serializers and the
frontend contract stay stable.

**Tech Stack:** Django 5.2, DRF, PostgreSQL 17, pytest/pytest-django, Docker Compose, Next.js (unchanged
in P4 except real login and chain context).

**Spec:** `docs/IMPLEMENTATION_ROADMAP.md` §P4, `docs/DATABASE_DESIGN.md`,
`docs/design/ACCOUNTS_USER.md` §4–§6, ADR-0008, ADR-0014, ADR-0015, ADR-0009, ADR-0011,
`docs/design/P3_IMPLEMENTATION_PLAN.md` §10.

## Global constraints

- Docs are the source of truth; every schema choice below needs owner approval before code (batch 0).
- Migrations apply from zero on PostgreSQL 17 in CI; no other PostgreSQL version is claimed.
- Every tenant-owned table carries `chain_id`, `created_at`, `updated_at`; timestamps `timestamptz` UTC.
- Deny by default: no membership ⇒ no tenant, never "all chains".
- `User` keeps `bigint` PK; users are deactivated, never deleted; erasure is anonymization (ADR-0015).
- Audit rows are append-only; the application role has no `UPDATE`/`DELETE` on the audit table.
- No real personal data in any environment (ADR-0015, stance a).
- The P3 API shapes and query-parameter policy are unchanged unless an ADR says otherwise.
- CI must stay green: `ruff check`, `ruff format --check`, `manage.py check`, full pytest, the
  PostgreSQL constraint tests with the skip checker, and the `backend`, `frontend`, `smoke`, `docker` jobs.

## Review focus

Five failures the spec implies but no single test name covers, each pinned to the batch that owns it:

1. **A pooled connection keeps a previous request's `app.current_chain`.** A user then sees another
   chain's rows. Pinned by `test_tenant_set_per_request_transaction` (batch 4).
2. **A new endpoint forgets the tenant filter.** List endpoints look fine; a guessed UUID returns data.
   Pinned by the per-endpoint leakage suite and `test_unscoped_calls_are_allow_listed` (batches 1, 4).
3. **A membership write path bypasses the service.** `bulk_create` or admin can create a second active
   chain or a branch from another chain. Pinned by the DB constraints and the service tests (batch 2).
4. **An audit or log line carries an email or a password** through an exception message or a serializer
   repr. Pinned by the log-capture and diff tests (batch 6).
5. **The loader silently maps two P2 keys to one UUID** or drops a defect row. Counts look plausible.
   Pinned by the idempotency, mapping-uniqueness and defect-count tests (batch 5).

## Scope

**In P4:** tenancy (`chain`, `branch`), `membership`, catalog and inventory schema, `branch_reporting_day`,
assortment, data-quality issues, `audit_log`, tenant-scoped managers, RLS and the role split, session
auth with the real RBAC matrix, Django admin lockdown, seed loader, ADR-0015 rules.

**Out of P4:** forecasting, alternatives, alerts logic and their tables (P5–P7); batch/expiry; real
data import; pricing; any UI redesign. Tables for P5–P7 are deferred to their phases (decision D7 below).

## Batch 0 — Decisions (docs only)

Two ADRs record the owner's decisions before any schema work. Nothing else in P4 depends on guesswork.

### Q19 — environment isolation (ADR-0016)

| Environment | Database | Credentials |
|---|---|---|
| Development | local Docker Compose PostgreSQL 17, disposable volume | local `.env`, never committed |
| Test | a dedicated `*_test` database on the same local/compose server, created and dropped by pytest | same local `.env` |
| CI | disposable `postgres:17` service container | throwaway values generated per run |
| Production (future) | separate managed PostgreSQL (Supabase), own instance and credentials | secrets from the platform, never in the repo |

Guard: the test settings refuse to run when the database name does not end in `_test`, and refuse a
host that is not loopback in development. No environment ever shares a database with another.

### Q20 — development credentials (ADR-0016)

`docker-compose.yml` and CI stop carrying literal values: `POSTGRES_PASSWORD`, `DATABASE_URL` and
`DJANGO_SECRET_KEY` come from environment variables, with `${VAR:?message}` so Compose fails loudly
when one is missing. `.env.example` documents the names only (no values). CI generates throwaway
values per run. This does not change the production secret strategy (still environment/platform
secrets).

### Schema and tenancy decisions (ADR-0017)

| ID | Decision | Recommendation | What becomes hard to change later |
|---|---|---|---|
| D1 | PK type | `UUIDField` (v4) for tenant-owned tables; `User` stays `bigint` (ADR-0004) | Changing PK types after data exists is a full rewrite |
| D2 | Return condition | add nullable `returned_units` and `restocked_units` to `inventory_transaction` with `CHECK (returned_units IS NULL AND restocked_units IS NULL) OR (restocked_units BETWEEN 0 AND returned_units)`; `quantity_delta` remains the stock effect (`+restocked_units` for a return) | Changes the ledger contract and every consumer |
| D3 | Reporting/transaction defects | new `data_quality_issue` table: `id, chain_id, branch_id, business_date (nullable), transaction_id (nullable), type, detected_at, details jsonb`, with `UNIQUE(chain_id, branch_id, business_date, type, transaction_id)` | Defect history and FK shape |
| D4 | Assortment | new `assortment(branch_id, product_id, tier)`, `UNIQUE(branch_id, product_id)`; missing row = not carried | P5 treats a missing row as "not carried", so a wrong shape misleads forecasts |
| D5 | Snapshot freshness | `freshness_status` stored, recomputed by the service on write | A stored derived value can drift; the service is the only writer |
| D6 | Supplier tables | create `supplier` and `product_supplier` in P4 (P5 needs `lead_time_days`) | Low cost now, migration later |
| D7 | Table scope | create only the tables P4 loads or tests; `forecast_result`, `alternative_suggestion`, `alert` come with P5–P7 | Creating empty unused tables now is speculative |
| D8 | DB roles / RLS | two roles: `pharmacy_owner` (DDL, migrations, seed) and `pharmacy_app` (runtime DML, RLS enforced, no `UPDATE`/`DELETE` on `audit_log`); tests switch with `SET LOCAL ROLE` | Role split and grants are security-critical and hard to retrofit |
| D9 | Tenant setting | `SET LOCAL app.current_chain = '<uuid>'` per request transaction; on `chain` the policy compares `id`, on tenant tables `chain_id`; no setting ⇒ zero rows | Every query path and connection must set it correctly |

**Batch 0 acceptance:** ADR-0016 and ADR-0017 accepted by the owner; ADR index updated; no schema code.

## Batch 1 — Tenancy foundation, RLS and audit table

**Files:** `backend/apps/tenancy/models.py` (Chain, Branch, base `TenantOwnedModel`, scoped manager),
`backend/apps/tenancy/middleware.py`, `backend/apps/tenancy/services.py`,
`backend/apps/audit/{models,apps,migrations}/`, `backend/config/settings.py`, migrations, tests.

**Deliverables**

- `Chain` (`id uuid, name unique, is_active, settings jsonb`) and `Branch`
  (`id uuid, chain_id, code, name, city, is_active`, `UNIQUE(chain_id, code)`).
- `TenantOwnedModel` (abstract: `chain_id`, `created_at`, `updated_at`) and a manager whose default
  queryset filters by the request tenant; the only escape hatch is an explicit `unscoped()` call.
- Tenant resolution middleware: derive the chain from the authenticated user's single active membership;
  no membership or an inactive membership yields no tenant.
- `audit_log` (`id uuid, chain_id, actor_id, action, object_type, object_id, at, diff jsonb`) with
  append-only grants for `pharmacy_app`.
- RLS: `ENABLE ROW LEVEL SECURITY` on `chain`, `branch` and `audit_log`; on `chain` the policy compares
  `id`, on the tenant tables `chain_id`; no setting ⇒ zero rows.
- Django admin: only `Chain` is registered as a model; no staff user, including the platform admin, can
  list or open tenant data. The first-`chain_admin` bootstrap is a restricted admin action implemented in
  batch 2, not a model registration.

**Acceptance tests**

- `test_rls_returns_zero_rows_without_chain_setting` and `test_rls_hides_other_chain` run as
  `pharmacy_app`.
- `test_app_role_cannot_update_or_delete_audit`.
- `test_no_membership_and_inactive_membership_see_no_tenant_data`.
- `test_admin_registry_contains_only_chain` (driven from `admin.site._registry`).
- `test_unscoped_calls_are_allow_listed` (AST/grep check, same style as the datagen allow-list test).
- Migrations apply from zero on PostgreSQL 17.

## Batch 2 — Membership and the RBAC matrix

**Files:** `backend/apps/accounts/models.py` (Membership), `backend/apps/accounts/permissions.py`,
`backend/apps/accounts/services.py`, admin bootstrap, migrations, tests.

**Deliverables**

- `Membership` with `UNIQUE(user, chain, branch, role)` `nulls_distinct=False`; branch-null rules per role;
  `user.chain_id == branch.chain_id` enforced in the service + tests.
- Service rules from ADR-0014: no self create/change/deactivate; last active `chain_admin` protected;
  re-adding an inactive role reactivates the row; at most one active chain per user; break-glass only
  when no active `chain_admin` can act, audited with the platform admin as actor.
- Authorization helper that evaluates a single `(role, scope)` membership and never unions permissions
  across memberships; DRF permission classes for the matrix.
- Platform admin: staff flag only; break-glass command with audit; no tenant data access.
- First-`chain_admin` bootstrap: a restricted admin action that creates the first `chain_admin` of a new
  chain, audited, and refuses when an active `chain_admin` already exists.

**Acceptance tests**

- Parametrized role × action matrix from ADR-0014, including the `branch_manager` in A / `pharmacist`
  in B case: approve in B only.
- `test_duplicate_membership_rejected_including_null_branch` (DB constraint).
- `test_readd_reactivates_and_does_not_duplicate`.
- `test_last_chain_admin_cannot_be_deactivated_or_demoted`.
- `test_nobody_changes_own_membership`.
- `test_break_glass_requires_no_active_chain_admin_and_is_audited`.
- `test_membership_branch_must_belong_to_same_chain`.

## Batch 3 — Catalog and inventory schema

**Files:** `backend/apps/catalog/models.py`, `backend/apps/inventory/models.py`,
`backend/apps/tenancy/models.py` (if shared constraints), migrations, tests.

**Deliverables**

- Catalog: `active_ingredient`, `product`, `product_ingredient`, `supplier`, `product_supplier`.
- Inventory: `inventory_snapshot`, `inventory_transaction` (with D2 columns), `branch_reporting_day`,
  `assortment`, `data_quality_issue`.
- Constraints and indexes: `UNIQUE(chain_id, sku)`, `UNIQUE(branch_id, product_id)` on snapshot,
  `UNIQUE(branch_id, business_date)` on reporting day, `UNIQUE(chain_id, external_ref)` where not null,
  `UNIQUE(branch_id, product_id)` on assortment; composite/chain-consistency checks; the indexes of
  DATABASE_DESIGN §4.
- Ledger append-only: no application write path updates or deletes transactions; corrections are new rows.

**Acceptance tests**

- Every constraint accepted/rejected case, DB-backed and executed on PostgreSQL 17.
- `test_branch_reporting_day_chain_must_match_branch`.
- `test_transaction_return_condition_check` (all null, valid pair, restocked > returned rejected).
- `test_ledger_has_no_update_or_delete_path` (service + ORM scan).
- `test_defect_detected_for_sale_without_reporting_day` stored in `data_quality_issue`.

## Batch 4 — ORM-backed API and the leakage suite

**Files:** `backend/apps/inventory/repository.py` (replace the CSV adapter), `services.py`,
`api/views.py`, `backend/config/settings.py`, tests.

**Deliverables**

- ORM repository with the same typed-row interface as the CSV adapter; services and serializers unchanged.
- Every endpoint resolves the tenant server-side; IDs are UUIDs; guessed IDs return 404, never another
  tenant's data.
- Real session login/logout against `Membership`; the P3 dev-user shim is retired or kept only behind
  an explicit development setting.
- Contract drift check stays green: no response-shape change without an ADR.

**Acceptance tests**

- Cross-tenant leakage suite for every endpoint: list, detail by guessed UUID, filter by another
  branch, write attempt, admin path, and the seed loader.
- `test_p3_contract_unchanged` (OpenAPI + response fixtures).
- `test_tenant_set_per_request_transaction` (RLS setting is present on every request path).
- `test_no_unscoped_query_outside_allow_list`.

## Batch 5 — Seed loader from P2 output

**Files:** `backend/apps/datagen/management/commands/load_synthetic_data.py`, loader service, tests.

**Deliverables**

- Idempotent loader, in FK order: chains → branches → users/memberships → ingredients → products →
  suppliers → assortment → reporting days → transactions → snapshots → defects.
- Streaming and size-parameterized; fixture and demo profiles; no hard-coded dataset sizes.
- Reconciliation report: row counts and a per-pair ledger check; defects loaded, not silently dropped.
- Seed runs as `pharmacy_owner`; the API runs as `pharmacy_app`.

**Acceptance tests**

- Same seed loaded twice ⇒ identical counts and no duplicates.
- `EndingStock = OpeningStock + Receipts + RestockedUnits - SoldUnits` holds per pair after load.
- Defect counts match the P2 report; a sale without a reporting day becomes a `data_quality_issue`.
- The loader rejects a reporting day or snapshot whose branch does not exist, and any cross-chain reference.
- The Docker image still has `Africa/Cairo` timezone data (carried over from P2, ADR-0012).

## Batch 6 — ADR-0015 rules

**Files:** `backend/apps/audit/service.py`, `backend/apps/accounts/services.py`,
`backend/config/settings.py`, management commands, tests.

**Deliverables**

- Audit writes for the listed actions, in the same transaction, ids-only diffs.
- Logging guard: no emails, full names, passwords, session ids, CSRF tokens or auth request bodies.
- Erasure by anonymization: replace `email`/`full_name`, deactivate, keep id and audit rows.
- Retention settings (`LOG_RETENTION_DAYS` 90, `AUDIT_RETENTION` chain-lifetime) with documented defaults.
- Model allow-list test: only `User.email` and `User.full_name` may hold personal data.

**Acceptance tests**

- `test_audit_diff_contains_no_email_or_full_name`.
- `test_logs_contain_no_email_password_session_or_csrf` (login success, login failure, membership change).
- `test_anonymize_user_keeps_id_and_audit`.
- `test_retention_defaults_come_from_settings`.
- `test_only_allow_listed_fields_hold_personal_data`.

## Batch 7 — Closing review and sign-off

**Deliverables**

- Full acceptance evidence: pytest counts, constraint-test checker output, cross-tenant suite result.
- Docs updated: roadmap P4 status, DATABASE_DESIGN status (schema decided), ADR index, open questions
  (Q19/Q20 closed), P4 plan marked implemented.
- Owner sign-off request; no P5 work starts before it.

## Acceptance criteria (roadmap §P4)

1. Cross-tenant leakage suite passes for every endpoint.
2. Each role's allowed and denied actions are tested against ADR-0014.
3. Unscoped queries exist only in an allow-listed place (AST/grep test).
4. RLS enforced with the application role; no setting ⇒ no rows.
5. Audit rows are append-only at API and DB layers.
6. ADR-0015 rules (audit content, logging, anonymization, retention) are covered by tests.
7. Seed loader reproduces the P2 fixture and demo datasets deterministically.
8. Migrations apply from zero on PostgreSQL 17; all CI jobs green.

## Risks

- **RLS plus connection pooling:** the chain setting must be transaction-local; a pooled connection that
  leaks a setting is a cross-tenant bug. Mitigation: `SET LOCAL` only, per-request transaction test.
- **Django admin leakage:** any accidental registration exposes cross-tenant data. Mitigation: registry
  test, admin path in the leakage suite, no staff access to tenant models.
- **Migrations from P3:** `accounts.0001_initial` is frozen; Membership and tenancy are new apps, so the
  risk is ordering and FK dependencies. Mitigation: apply from zero in CI every PR.
- **P3 contract drift:** the adapter swap can change response shapes. Mitigation: OpenAPI drift check and
  pinned response fixtures.
- **Seed key mapping:** P2 business keys (`chain-01`) are strings; the permanent schema uses UUIDs.
  Mitigation: a mapping table written by the loader and asserted by tests.
- **Timezone:** `Africa/Cairo` DST affects `business_date`; loading must reuse the generator's rule.
- **Scope creep:** forecasting and alert tables are not created. Mitigation: D7 and the P5/P7 gates.

## Owner decisions needed before batch 1

| ID | Question | Recommendation |
|---|---|---|
| Q19 | How dev/test/prod databases are separated | The table in batch 0 |
| Q20 | Replace compose/CI credentials with env vars | Yes, fail-loudly variables |
| D1 | UUID vs bigint PKs | UUID for tenant tables, `User` stays bigint |
| D2 | Return-condition storage | Two nullable columns + CHECK |
| D3 | Defect storage | `data_quality_issue` table |
| D4 | Assortment storage | `assortment` table |
| D7 | Table scope in P4 | Defer P5–P7 tables |
| D8 | DB role split | `pharmacy_owner` + `pharmacy_app` |

Everything else in this plan is a builder-level call and does not need approval.
