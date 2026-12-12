# P4 — Database & Multi-tenancy: Implementation Plan

> **For agentic workers:** use `superpowers:subagent-driven-development` or
> `superpowers:executing-plans` to implement this plan batch by batch. Steps use checkbox (`- [ ]`)
> syntax. No batch starts before the previous batch's acceptance tests pass and the owner approves.
>
> **Batch count:** this plan has **eight batches, numbered 0 to 7**. Batch 0 is not optional and is
> not docs-only any more: it provisions the two database roles, the two connection URLs, the
> request transaction and the CI enforcement before any tenant table exists. The ADRs recording the
> decisions are [ADR-0016](../adr/0016-database-environments-roles-and-tenant-context.md) (Q19, Q20,
> roles, tenant context, audit, admin, loader) and
> [ADR-0017](../adr/0017-p4-schema-shape-and-deferrals.md) (identifiers, returns, issues,
> assortment, deferrals, membership races, test split, ADR-0015 details). Both were accepted on
> 2026-12-11, and this plan was approved by the owner on 2026-12-11 (merge of PR #37). Implementation
> starts with Batch 0.

**Goal:** Replace the P3 file-backed read API with a real PostgreSQL schema, tenant isolation
(application scoping + RLS), session auth and the five-role RBAC matrix, loaded from the P2 generator,
with the `pharmacy_owner`/`pharmacy_app` split exercised by the same paths in development and CI.

**Architecture:** Shared schema, `chain_id` on every tenant-owned row (D1, ADR-0008). Three isolation
layers: tenant-scoped managers (primary), PostgreSQL RLS with a separate application role and
`FORCE ROW LEVEL SECURITY` (defence in depth), and a cross-tenant leakage suite for every endpoint,
the auth endpoints, the admin path and the loader. A request-wide transaction sets
`app.current_user` and then `app.current_chain` with `set_config(..., true)`; no setting means zero
rows. The P3 adapter boundary is kept: only `apps/inventory/repository.py` is replaced by an ORM
repository, so services, serializers and the frontend contract stay stable. Public identifiers stay
the P2 business codes; internal keys are UUIDs (ADR-0017 a).

**Tech Stack:** Django 5.2, DRF, PostgreSQL 17, pytest/pytest-django, Docker Compose, Next.js
(unchanged in P4 except real login and chain context).

**Spec:** `docs/IMPLEMENTATION_ROADMAP.md` §P4, `docs/DATABASE_DESIGN.md`,
`docs/design/ACCOUNTS_USER.md` §4–§6, ADR-0008, ADR-0014, ADR-0015, ADR-0009, ADR-0011,
ADR-0016, ADR-0017, `docs/design/P3_IMPLEMENTATION_PLAN.md` §10.

## Global constraints

- Docs are the source of truth; ADR-0016 and ADR-0017 are accepted. No schema work starts before
  batch 0's role provisioning, two URLs, request transaction and CI checker are in place.
- Every tenant-owned table carries `chain_id`, `created_at`, `updated_at`; timestamps `timestamptz`
  UTC. Every tenant model declares `UUIDField(primary_key=True)` explicitly; `User` keeps `bigint`
  (ADR-0004, ADR-0017 a).
- Two database aliases: `default` = `DATABASE_URL` (`pharmacy_app`), `admin` =
  `DATABASE_ADMIN_URL` (`pharmacy_owner`). The owner is never the runtime API role; the app owns
  nothing and has `NOSUPERUSER`, `NOBYPASSRLS`, `NOCREATEDB`, `NOCREATEROLE`.
- Every tenant table has `ENABLE` **and** `FORCE ROW LEVEL SECURITY`, a `USING` policy and a
  `WITH CHECK` policy. For `pharmacy_app`, no `app.current_chain` setting means zero rows. The one
  owner exception is the `chain` bootstrap policy in ADR-0016 d, and it is tested.
- Each request runs inside one `transaction.atomic(using="default")` opened by the tenant middleware;
  `set_config('app.current_user', ..., true)` happens before the membership query, and
  `set_config('app.current_chain', ..., true)` after it. `SET LOCAL`/`set_config` outside that
  transaction is a no-op and is covered by a negative test.
- Public API identifiers are the P2 business codes (`chain-01`, `branch-01-01`, `prod-01-0001`),
  scoped per chain. Internal UUIDs are not exposed. Another chain's object returns 404; malformed
  or missing parameters remain 400 (ADR-0017 a).
- Returns use `returned_units`/`restocked_units` with the full CHECK; `quantity_delta =
  restocked_units` for a return. Data-quality issues use the P2 identity with `NULLS NOT DISTINCT`;
  assortment has a direct `chain_id` and stores the current period only (ADR-0017 b–d).
- `forecast_result` (P5), `alternative_suggestion` (P6) and `alert` (P7) are not created in P4;
  `batch` stays future. No empty speculative tables (ADR-0017 e).
- Deny by default: no membership or inactive membership ⇒ no tenant, never "all chains". Users are
  deactivated, never deleted; erasure is anonymization (ADR-0015).
- Audit rows are append-only; the app has `SELECT, INSERT` only. The direct insert is checked by RLS
  (`actor_id = app.current_user`, `chain_id = app.current_chain`) and an action CHECK allow-list; no
  `SECURITY DEFINER` function (ADR-0016 e).
- Django admin is mounted only when `DEBUG` is true; `User` and `Group` are unregistered; only
  `Chain` is registered, read-only, through the `admin` alias. Platform writes are audited
  management commands with `--actor` (ADR-0016 f).
- The seed loader is a management command only, uses `DATABASE_ADMIN_URL`, refuses non-`DEBUG`
  without `--allow-non-debug`, is not importable by API code, is idempotent, and loads P2 output only
  (no users/memberships) (ADR-0016 g).
- No real personal data in any environment (ADR-0015, stance a).
- The P3 API shapes and query-parameter policy are unchanged except the 404 rule above, which is
  pinned by the contract test.
- CI must stay green: `ruff check`, `ruff format --check`, `manage.py check`, full pytest, the
  PostgreSQL tests with the extended skip checker, and the `backend`, `frontend`, `smoke`, `docker`
  jobs. Each batch adds its executed DB tests to the checker's required list in the same commit.

## Review focus

Five failures the spec implies but no single test name covers, each pinned to the batch that owns it:

1. **A pooled connection keeps a previous request's chain.** A user then sees another chain's rows.
   Pinned by `test_connection_reuse_does_not_leak_chain` and the `set_config(..., true)` negative
   test (batch 1).
2. **A new endpoint forgets the tenant filter.** List endpoints look fine; a guessed public code
   returns data. Pinned by the per-endpoint leakage suite, `test_other_chain_object_returns_404` and
   `test_unscoped_calls_are_allow_listed` (batches 1, 4).
3. **A membership write path bypasses the service.** `bulk_create` or admin can create a second
   active chain or a branch from another chain. Pinned by the DB CHECKs, the composite FK and the
   `FOR UPDATE` race tests (batch 2).
4. **An audit or log line carries an email or a password** through an exception message or a
   serializer repr. Pinned by the log-capture and diff tests, including validation and exception
   paths (batch 6).
5. **The loader silently maps two P2 keys to one UUID** or drops a defect row. Counts look plausible.
   Pinned by the idempotency, mapping-uniqueness, duplicate-transaction and defect-count tests
   (batch 5).

## Scope

**In P4:** tenancy (`chain`, `branch`, `membership`), role provisioning and the two DB URLs, tenant
middleware and request transaction, RLS with `ENABLE` + `FORCE`, `audit_log`, catalog and inventory
schema, `branch_reporting_day`, assortment, data-quality issues, tenant-scoped managers, session
auth with the real RBAC matrix, Django admin lockdown, platform management commands, seed loader,
ADR-0015 rules.

**Out of P4:** forecasting, alternatives, alerts logic and their tables (P5–P7); batch/expiry; real
data import; pricing; any UI redesign. The P5–P7 tables are deferred to their phases (ADR-0017 e).

## Batch 0 — Decisions, provisioning and environment foundation

**Files:** `docs/adr/0016-...`, `docs/adr/0017-...`, `docs/adr/README.md`; `docker-compose.yml`,
root/backend `.env.example`, `README.md`; `backend/config/settings.py`; `backend/scripts/`
(provisioning, grants and the test-database bootstrap); `backend/apps/tenancy/middleware.py`
(transaction wrapper); `.github/workflows/ci.yml`, `.github/scripts/check_db_tests_executed.py`;
tests.

**Deliverables**

- ADR-0016 and ADR-0017 accepted; ADR index updated; `OPEN_QUESTIONS.md` Q19/Q20 closed; roadmap and
  design docs aligned.
- Q19 guard: pytest-django's `test_` **prefix**, read from `DATABASES["default"]["TEST"]["NAME"]` (or
  the resolved connection name); refuse a non-`test_` name; allow `--reuse-db` only for that name;
  refuse a non-loopback host in development. `RUN_DB_CONSTRAINT_TESTS=1` stays explicit.
- Q20: Compose uses `${POSTGRES_PASSWORD:?}`, `${DJANGO_SECRET_KEY:?}`, `${DATABASE_URL:?}` and
  `${DATABASE_ADMIN_URL:?}` with no defaults. Root and backend `.env.example` hold names/placeholders
  only. CI sets throwaway values in the `backend`, `smoke` and `docker` jobs, including the variables
  `docker compose config --quiet` needs. README uses PowerShell (`Copy-Item`) and documents the
  required values.
- Versioned, idempotent provisioning: `pharmacy_owner` (`LOGIN`, `NOSUPERUSER`, `NOBYPASSRLS`,
  `NOCREATEDB`, `NOCREATEROLE`, owns the schema) and `pharmacy_app` (same attributes, owns nothing,
  explicit per-table grants). Compose init and a CI step run the script; the app never does.
- Runtime grant exception: `pharmacy_app` receives `SELECT` on `django_migrations` because
  `runserver` reads the migration recorder before serving (Compose API and Playwright); it never
  writes the table and never migrates.
- Test database bootstrap (approved 2026-12-11): neither role has `CREATEDB`; `scripts/test_db.py`
  uses the bootstrap superuser to create `test_<name>` owned by `pharmacy_owner`, migrates and grants
  through `admin`, and pytest reuses it with `--reuse-db` and `TEST["MIGRATE"] = False`.
  `backend/tests/conftest.py` overrides `django_db_setup` to point at the prepared database instead
  of calling Django's `setup_databases`; `TEST["MIGRATE"] = False` alone is not enough. Both roles
  keep `NOCREATEDB`, and only the bootstrap superuser creates the test database.
- Two Django aliases: `default` = `DATABASE_URL`, `admin` = `DATABASE_ADMIN_URL`. `DISABLE_SERVER_
  SIDE_CURSORS=True` when a transaction pool is used. A static allow-list proves no API/runtime
  module uses `admin`.
- Request transaction: `TenantContextMiddleware` wraps every request in
  `transaction.atomic(using="default")` and sets/clears a probe GUC. Full user/chain resolution is
  batch 1; the transaction and pool behavior are already tested here.
- CI: `check_db_tests_executed.py` is phase-aware; each completed batch adds its own executed database
  test names to `PHASES` in the same commit, and the union is required. A missing, skipped or failed
  required test fails the job, and any test in a required module skipped for the database-gate reason
  fails even if it is not on the required list. The checker never replaces pytest's own result.

**Acceptance tests**

- `test_q19_guard_refuses_a_non_test_database`, `test_q19_guard_accepts_pytest_django_test_name`.
- `test_q20_compose_and_ci_have_no_literal_secrets`, `test_q20_compose_fails_when_a_required_variable_is_missing`,
  `test_q20_docker_job_sets_the_compose_variables`.
- `test_app_role_is_not_table_owner_and_cannot_bypass_rls` (role attributes and table ownership;
  the RLS flags are extended in batch 1), `test_two_database_urls_are_distinct_and_admin_is_not_runtime`.
- `test_provisioning_is_idempotent`, `test_app_grants_match_the_declared_allow_list`.
- `test_p4_rls_and_audit_tests_are_required_by_ci` (a synthetic JUnit with a missing P4 test fails).
- `test_request_transaction_wraps_the_view` (a probe setting is visible in the view and gone after).

**Status (2026-12-12):** Complete. Merged in PR #38 (merge commit `71f1973`). Deviations recorded
during batch 0: the approved test-database bootstrap and `django_db_setup` override; `SELECT` on
`django_migrations` for `pharmacy_app` because `runserver` reads it; the README's Docker/smoke
migration commands use `--database=admin` plus `grant_app_privileges`; the P3 request tests are
marked `django_db` because the new middleware opens a transaction on every request; and the CI
checker checks the phase-required names plus the accounts `test_db_*` convention rather than every
test in the newer modules.

## Batch 1 — Tenancy foundation, membership table, RLS, audit and admin lockdown

**Files:** `backend/apps/tenancy/models.py` (Chain, Branch, base `TenantOwnedModel`, scoped manager),
`backend/apps/accounts/models.py` (Membership table), `backend/apps/tenancy/middleware.py`,
`backend/apps/tenancy/services.py`, `backend/apps/audit/{models,apps,migrations}/`,
`backend/apps/accounts/admin.py`, `backend/config/{settings,urls}.py`, migrations, tests.

**Deliverables**

- `Chain` (`id uuid, code unique = P2 chain_id, name, is_active, settings jsonb`) and `Branch`
  (`id uuid, chain_id, code = P2 branch_id, name, city, is_active`, `UNIQUE(chain_id, code)`,
  `UNIQUE(chain_id, id)` for the composite FKs).
- `Membership` table shape (UUID PK, `user_id bigint`, `chain_id`, `branch_id` nullable, `role`,
  `is_active`, timestamps) with the ADR-0017 f CHECKs, `UNIQUE(..., nulls_distinct=False)` and the
  composite `(chain_id, branch_id)` FK. Rules and services are batch 2.
- `TenantOwnedModel` (abstract: explicit UUID PK, `chain_id`, `created_at`, `updated_at`) and a
  manager whose default queryset filters by the request tenant; the only escape hatch is an explicit
  `unscoped()` call, allow-listed by an AST/grep test.
- Tenant resolution middleware: open the request transaction; set `app.current_user` from the
  session; read active memberships (the membership self-select policy makes this possible before a
  chain is known); set `app.current_chain` only when exactly one chain resolves. No membership,
  inactive membership or more than one active chain ⇒ no chain setting.
- `audit_log` (`id uuid, chain_id, actor_id, action, object_type, object_id, at, diff jsonb`) with the
  action CHECK allow-list, `SELECT, INSERT` grants only, and the RLS `WITH CHECK` on actor and chain.
  `SELECT` is limited to an active `chain_admin` of the current chain.
- RLS on `chain`, `branch`, `membership` and `audit_log`: `ENABLE` + `FORCE`, `USING` and `WITH
  CHECK`, the `chain` bootstrap policy for `pharmacy_owner`, and the membership self-select policy
  (`FOR SELECT` only; its `USING` is never a `WITH CHECK`, so membership writes use the tenant policy).
- Django admin: mounted only when `DEBUG`; `User` and `Group` unregistered; `Chain` only, read-only,
  queryset through the `admin` alias; no tenant model registered. Outside `DEBUG`, `/admin/` is 404.
- Migrations apply from zero on PostgreSQL 17; the per-table grants command covers the new tables.

**Acceptance tests**

- `test_membership_resolution_before_chain_context` (login resolves the membership with the chain
  setting still unset).
- `test_rls_returns_zero_rows_without_chain_setting`, `test_rls_hides_other_chain`.
- `test_rls_insert_update_delete_with_check` for chain, branch, membership and audit (extended to the
  catalog/inventory tables in batch 3).
- `test_membership_self_policy_is_select_only` (as `pharmacy_app`, a membership insert for
  `app.current_user` into another chain is rejected; `pg_policies` shows `cmd = SELECT`).
- `test_connection_reuse_does_not_leak_chain`; `test_set_local_outside_atomic_is_a_no_op`.
- `test_app_role_is_not_table_owner_and_cannot_bypass_rls` (RLS flags on every table created so far).
- `test_admin_registry_has_only_chain_no_user_group_no_tenant_models`,
  `test_admin_is_not_mounted_outside_debug`, `test_staff_without_membership_gets_no_tenant_data`.
- `test_audit_insert_is_least_privilege`, `test_audit_unknown_action_rejected`.
- `test_unscoped_calls_are_allow_listed`; migrations from zero.

## Batch 2 — Membership services, the RBAC matrix and platform operations

**Files:** `backend/apps/accounts/services.py`, `backend/apps/accounts/permissions.py`,
`backend/apps/accounts/management/commands/{create_chain,bootstrap_chain_admin,break_glass,list_chains}.py`,
`backend/apps/tenancy/services.py`, migrations, tests.

**Deliverables**

- Service rules from ADR-0014: no self create/change/deactivate; last active `chain_admin` protected;
  re-adding an inactive role reactivates the row; at most one active chain per user; break-glass only
  when no active `chain_admin` with an active user exists; audited with the platform admin as actor.
- Every membership change locks the chain row with `SELECT ... FOR UPDATE` in the same transaction;
  the last-admin and break-glass checks re-read after the lock. Two concurrent commands cannot both
  succeed.
- Authorization helper that evaluates a single `(role, scope)` membership and never unions
  permissions across memberships; DRF permission classes for the matrix; the full permission-map
  unit test covers every ADR-0014 cell, including P5/P6 actions as policy-only decisions.
- Platform commands: `create_chain`, `bootstrap_chain_admin`, `break_glass`, `list_chains`; all use
  the `admin` alias, require `--actor` (active staff), set `app.current_user` to that actor in their
  transaction before writing, write exactly one audit row, and refuse non-staff/inactive actors.
  Bootstrap refuses when an active `chain_admin` exists; break-glass refuses when one exists and locks
  the chain otherwise.
- Platform admin remains a staff flag only: no tenant data through `default`, no bypass of tenant
  resolution. The first-`chain_admin` bootstrap is a command, not a Django admin action.
- P4 tests its own endpoints; P5/P6 add endpoint tests for replenishment/alternatives when those
  endpoints exist. The full permission map is tested now.

**Acceptance tests**

- `test_permission_map_matches_adr_0014`; `test_p4_endpoints_allowed_and_denied_per_role`.
- `test_duplicate_membership_rejected_including_null_branch` (DB constraint);
  `test_membership_branch_must_belong_to_same_chain`; `test_membership_db_checks`.
- `test_readd_reactivates_and_does_not_duplicate`; `test_nobody_changes_own_membership`.
- `test_last_chain_admin_cannot_be_deactivated_or_demoted` and `test_last_chain_admin_race`.
- `test_break_glass_requires_no_active_chain_admin_and_is_audited` and `test_break_glass_race`.
- `test_platform_admin_can_list_chains_through_the_admin_path`;
  `test_platform_commands_require_an_active_staff_actor` (also asserts the audit row's `actor_id`
  equals `app.current_user`, which the command set to the actor);
  `test_bootstrap_chain_admin_refuses_when_one_exists`.
- `test_deactivated_user_cannot_authenticate`.

## Batch 3 — Catalog and inventory schema

**Files:** `backend/apps/catalog/models.py`, `backend/apps/inventory/models.py`,
`backend/apps/tenancy/models.py` (shared constraints), migrations, tests.

**Deliverables**

- Catalog: `active_ingredient`, `product` (`code` = P2 `product_id`, `UNIQUE(chain_id, code)`),
  `product_ingredient`, `supplier` (`code` = P2 `supplier_id`), `product_supplier`.
- Inventory: `inventory_snapshot`, `inventory_transaction` (full return CHECK from ADR-0017 b),
  `branch_reporting_day`, `assortment` (direct `chain_id`, current only, ADR-0017 d),
  `data_quality_issue` (P2 identity, nullable fields, `NULLS NOT DISTINCT`, ADR-0017 c).
- Constraints and indexes: `UNIQUE(chain_id, sku/code)`, `UNIQUE(branch_id, product_id)` on snapshot,
  `UNIQUE(branch_id, business_date)` on reporting day, `UNIQUE(chain_id, external_ref)` where not
  null, `UNIQUE(chain_id, branch_id, product_id)` on assortment; composite/chain-consistency FKs;
  the indexes of DATABASE_DESIGN §4. `external_ref` stays unique; a duplicate P2 transaction becomes
  a `data_quality_issue` rather than a second ledger row.
- RLS `ENABLE` + `FORCE`, `USING` and `WITH CHECK` on every new tenant table; per-table grants in the
  same migration batch.
- Ledger append-only: no application write path updates or deletes transactions; corrections are new
  rows. `freshness_status` is written only by the service.
- No `forecast_result`, `alternative_suggestion` or `alert` table; `batch` stays future.

**Acceptance tests**

- Every constraint accepted/rejected case, DB-backed and executed on PostgreSQL 17.
- `test_transaction_return_condition_check` (all null, valid pair, restocked > returned rejected,
  `quantity_delta` mismatch rejected); `test_return_quantity_delta_matches_restocked`;
  `test_return_columns_only_on_return`; `test_return_units_are_non_negative_and_bounded`.
- `test_branch_reporting_day_chain_must_match_branch`; `test_assortment_chain_id_is_direct_and_matches_parents`;
  `test_assortment_unique_pair_and_current_only`.
- `test_p2_issue_identity_round_trip` (schema-level; the loader round-trip is batch 5);
  `test_issue_identity_dedupes_with_nulls`; `test_issue_product_code_may_be_unknown`.
- `test_deferred_tables_do_not_exist_in_p4`; `test_p4_creates_only_loaded_or_tested_tables`.
- `test_rls_insert_update_delete_with_check` extended to every catalog/inventory table.
- `test_ledger_has_no_update_or_delete_path` (service + ORM scan);
  `test_defect_detected_for_sale_without_reporting_day` stored in `data_quality_issue`.
- `test_freshness_status_is_written_only_by_the_service` (schema/service scan; the API path is
  batch 4).

## Batch 4 — ORM-backed API, public identifiers and the leakage suite

**Files:** `backend/apps/inventory/repository.py` (replace the CSV adapter), `services.py`,
`api/views.py`, `backend/config/settings.py`, tests.

**Deliverables**

- ORM repository with the same typed-row interface as the CSV adapter; services and serializers
  unchanged. Public lookups resolve `(current chain, P2 code)`; internal UUIDs stay internal.
- Every endpoint resolves the tenant server-side; another chain's object returns 404, malformed or
  missing parameters remain 400. The P3 contract test pins both.
- Real session login/logout against `Membership`; the P3 dev-user shim is retired or kept only behind
  an explicit development setting (ADR-0013).
- Cross-tenant leakage suite for every endpoint: list, detail by guessed code, filter by another
  branch, write attempt, auth endpoints, admin path and the seed loader. `test_unscoped_calls_are_allow_listed`
  stays green.
- Contract drift check: response shapes and public identifier values unchanged; the 404 change is the
  only documented difference.
- `test_freshness_status_is_written_only_by_the_service` is completed at the API/service layer.

**Acceptance tests**

- `test_public_identifier_strategy`; `test_other_chain_object_returns_404`;
  `test_tenant_models_declare_uuid_primary_keys`.
- `test_p3_contract_unchanged` (OpenAPI + response fixtures; 404 case included).
- `test_tenant_set_per_request_transaction`; `test_no_unscoped_query_outside_allow_list`.
- `test_leakage_suite_covers_auth_admin_and_loader`; the per-endpoint leakage suite passes.
- `test_freshness_status_is_written_only_by_the_service`.

## Batch 5 — Seed loader from P2 output

**Files:** `backend/apps/datagen/management/commands/load_synthetic_data.py`, loader service, tests.

**Deliverables**

- `load_synthetic_data` management command only; uses `DATABASE_ADMIN_URL`; requires `--actor`
  (active staff, same refusal rules); sets `app.current_user` to the actor in the load transaction
  before the first audit row; refuses `DEBUG=False` without `--allow-non-debug`; not importable by API
  code (AST allow-list); sets `app.current_chain` per chain.
- Idempotent loader in P2 FK order: chains → branches → ingredients → products → product
  ingredients → suppliers → product suppliers → assortment → branch reporting days → transactions →
  snapshots → data-quality issues. **No users/memberships**: P2 does not emit them; the development
  and bootstrap commands create them.
- Streaming and size-parameterized; fixture and demo profiles; no hard-coded dataset sizes.
- Mapping documented: P2 `chain_id`/`branch_id`/`product_id`/`supplier_id` → `code` columns; P2
  transaction `external_ref` → `inventory_transaction.external_ref`; P2 issue `detail` → `detail`;
  duplicate `external_ref` → `data_quality_issue`, first row kept; empty issue fields → NULL.
- Reconciliation report: row counts and a per-pair ledger check; defects loaded, not silently
  dropped. Cross-chain references fail before insert.

**Acceptance tests**

- `test_seed_loader_is_not_importable_by_the_api`;
  `test_seed_loader_refuses_non_debug_without_flag`; `test_loader_is_idempotent`;
  `test_loader_uses_the_admin_alias`.
- `test_loader_rejects_cross_chain_references`; `test_loader_records_duplicate_transactions`.
- `test_seed_loader_requires_an_active_staff_actor` (missing/non-staff/inactive refused before any
  write; with a valid actor, `app.current_user` and the seed-load audit row's `actor_id` match).
- `test_p2_issue_identity_round_trip` (all issue types, empty fields, dedupe with NULLs).
- Same seed loaded twice ⇒ identical counts and no duplicates.
- `EndingStock = OpeningStock + Receipts + RestockedUnits - SoldUnits` holds per pair after load.
- Defect counts match the P2 report; a sale without a reporting day becomes a `data_quality_issue`.
- The Docker image still has `Africa/Cairo` timezone data (carried over from P2, ADR-0012).

## Batch 6 — ADR-0015 rules

**Files:** `backend/apps/audit/service.py`, `backend/apps/accounts/services.py`,
`backend/config/settings.py`, management commands, tests.

**Deliverables**

- Audit writes for the listed actions, in the same transaction, ids-only diffs. The actor comes from
  the session; the action is in the allow-list; no `UPDATE`/`DELETE`.
- Logging guard: no emails, full names, passwords, session ids, CSRF tokens or auth request bodies,
  including serializer validation errors, database integrity errors and start-up errors.
- Erasure by anonymization: replace `email`/`full_name`, deactivate, keep id and audit rows. The
  anonymized email passes all four `User` CHECKs, is unique, and retries on collision.
- Retention settings: `LOG_RETENTION_DAYS` (positive integer, default 90) and `AUDIT_RETENTION`
  (`chain_lifetime` or a positive integer number of days), validated at start-up and by
  `manage.py check`; invalid values raise `ImproperlyConfigured`.
- Model allow-list test: only `User.email` and `User.full_name` may hold personal data; the rule is
  concrete (field-name patterns and a model scan), not a vague prose check.
- Only `chain_admin` reads the audit log and other users' emails (API and RLS for audit).

**Acceptance tests**

- `test_audit_diff_contains_no_email_or_full_name`; `test_audit_actor_comes_from_session`;
  `test_only_chain_admin_reads_audit_and_other_emails`.
- `test_logs_contain_no_email_password_session_or_csrf` and
  `test_logs_contain_no_pii_on_validation_and_exception_paths`.
- `test_anonymize_user_keeps_id_and_audit`; `test_anonymized_email_does_not_collide`.
- `test_retention_defaults_come_from_settings`; `test_retention_settings_reject_invalid_values`.
- `test_only_allow_listed_fields_hold_personal_data`.

## Batch 7 — Closing review and sign-off

**Deliverables**

- Full acceptance evidence: pytest counts, the extended constraint-test checker output, the
  cross-tenant suite result, and the role/provisioning evidence.
- Docs updated: roadmap P4 status, DATABASE_DESIGN status (schema decided; §7 deferrals), ADR index,
  open questions (Q19/Q20 closed), P4 plan marked implemented.
- Owner sign-off request; no P5 work starts before it.

## Test assignment — all 20 review tests

Every test the 2026-12-11 review listed is assigned to a batch. A name in two batches means the
first batch creates the schema/mechanism and the second completes the behavior.

| # | Test | Batch |
|---|---|---|
| 1 | `test_app_role_is_not_table_owner_and_cannot_bypass_rls` | 0 (role), 1 (RLS flags) |
| 2 | `test_membership_resolution_before_chain_context` | 1 |
| 3 | `test_platform_admin_can_list_chains_through_the_admin_path` | 2 |
| 4 | `test_rls_insert_update_delete_with_check` | 1 (core), 3 (all tables) |
| 5 | `test_connection_reuse_does_not_leak_chain` | 1 |
| 6 | `test_admin_registry_has_no_user_group_or_tenant_models` | 1 |
| 7 | `test_audit_insert_is_least_privilege`, `test_audit_actor_comes_from_session`, `test_audit_unknown_action_rejected` | 1 (DB), 6 (session/actions) |
| 8 | `test_only_chain_admin_reads_audit_and_other_emails` | 6 |
| 9 | `test_last_chain_admin_race`, `test_break_glass_race` | 2 |
| 10 | `test_p4_rls_and_audit_tests_are_required_by_ci` | 0 |
| 11 | `test_q19_guard_refuses_a_non_test_database`, `test_q20_compose_and_ci_have_no_literal_secrets` | 0 |
| 12 | `test_seed_loader_is_not_importable_by_the_api`, `test_seed_loader_refuses_non_debug_without_flag`, `test_loader_is_idempotent` | 5 |
| 13 | `test_p2_issue_identity_round_trip` | 3 (schema), 5 (loader) |
| 14 | `test_return_quantity_delta_matches_restocked`, `test_return_columns_only_on_return` | 3 |
| 15 | `test_public_identifier_strategy` | 4 |
| 16 | `test_anonymized_email_does_not_collide` | 6 |
| 17 | `test_deactivated_user_cannot_authenticate` | 2 |
| 18 | `test_retention_settings_reject_invalid_values` | 6 |
| 19 | `test_logs_contain_no_pii_on_validation_and_exception_paths` | 6 |
| 20 | `test_freshness_status_is_written_only_by_the_service` | 3 (scan), 4 (API) |

Two follow-up tests added on 2026-12-11 are assigned to the batch that introduces the behavior:
`test_membership_self_policy_is_select_only` to batch 1, and
`test_seed_loader_requires_an_active_staff_actor` to batch 5. They are not part of the original 20
review tests.

## Acceptance criteria (roadmap §P4)

1. Cross-tenant leakage suite passes for every endpoint, including auth endpoints, the admin path
   and the seed loader.
2. P4's own endpoints have an allowed and a denied request per role, and the full ADR-0014
   permission map is unit-tested. P5/P6 add endpoint tests for their actions when those endpoints
   exist (ADR-0017 g).
3. Unscoped queries exist only in an allow-listed place (AST/grep test).
4. RLS is enforced with `pharmacy_app`: every tenant table has `ENABLE` + `FORCE`, `USING` and
   `WITH CHECK`; no setting ⇒ no rows; the app role is not the owner and cannot bypass RLS.
5. Audit rows are append-only at API and DB layers; the app has `SELECT, INSERT` only; actor and
   chain are checked by RLS; the action is in the allow-list.
6. ADR-0015 rules (audit content, logging, anonymization, retention) are covered by tests, including
   the anonymization collision and the validation/exception log paths.
7. Seed loader reproduces the P2 fixture and demo datasets deterministically, is idempotent, refuses
   non-`DEBUG` without the flag, and is not importable by the API.
8. Migrations apply from zero on PostgreSQL 17; all CI jobs are green; the extended checker proves
   the P4 DB tests executed.
9. Q19/Q20 are enforced: the `test_` prefix guard, fail-loudly Compose variables, no literal
   secrets, throwaway CI values, and the docker job's environment.
10. Public identifiers stay the P2 business codes; the only contract change is 404 for another
    chain's object, pinned by the contract test.

## Risks

- **Role provisioning drift:** a new table without a grant or RLS policy is invisible or open.
  Mitigation: grants and RLS in the same migration batch; a catalog/allow-list test; provisioning is
  idempotent and versioned in Compose and CI.
- **Pooled connection leaks:** a transaction-local setting is discarded at commit, but a
  session-level setting would survive. Mitigation: middleware-owned `atomic()`; `set_config(...,
  true)` only; two-request reuse test; negative test for a setting outside `atomic()`.
- **Tenant resolution is circular:** membership must be read before the chain is known. Mitigation:
  `app.current_user` first, the membership self-select policy, then `app.current_chain`; the platform
  admin uses the owner `chain` bootstrap policy, not tenant data.
- **Django admin leakage:** any accidental registration exposes cross-tenant data. Mitigation:
  admin mounted only in `DEBUG`; `User`/`Group` unregistered; only read-only `Chain` through the
  `admin` alias; registry and no-staff-data tests; admin path in the leakage suite.
- **Public identifier drift:** replacing the P3 codes with UUIDs breaks the route and smoke test.
  Mitigation: public codes, `(chain_id, code)` uniqueness, contract test, 404 pinned.
- **Migrations from P3:** `accounts.0001_initial` is frozen; Membership and tenancy are new apps, so
  the risk is ordering and FK dependencies. Mitigation: apply from zero in CI every PR.
- **P3 contract drift:** the adapter swap can change response shapes. Mitigation: OpenAPI drift check
  and pinned response fixtures; the 404 change is the only documented difference.
- **Seed key mapping and duplicates:** P2 keys are strings; duplicates and empty issue fields are
  deliberate defects. Mitigation: `(chain, code)` uniqueness, idempotent loader, duplicate →
  `data_quality_issue`, mapping tests.
- **Timezone:** `Africa/Cairo` DST affects `business_date`; loading must reuse the generator's rule.
- **Scope creep:** forecasting and alert tables are not created. Mitigation: ADR-0017 e and the
  P5/P7 gates.
- **Owner policy exception:** the `chain` bootstrap policy is the only owner bypass. Mitigation: it
  is limited to `chain` `SELECT`/`INSERT`, tested, and absent from every other tenant table.

## Owner decisions — recorded

| ID | Decision | Recorded in |
|---|---|---|
| Q19 | Separate dev/test/CI/prod databases; `test_` prefix guard; no shared credentials | ADR-0016 a |
| Q20 | `${VAR:?}` Compose, placeholder-only `.env.example`, throwaway CI values, docker job env | ADR-0016 b |
| D1 | UUID internal PKs; P2 business codes stay public; `User` bigint | ADR-0017 a |
| D2 | `returned_units`/`restocked_units` with the full CHECK | ADR-0017 b |
| D3 | `data_quality_issue` on the P2 identity, nullable, `NULLS NOT DISTINCT` | ADR-0017 c |
| D4 | `assortment` with `chain_id`, current only | ADR-0017 d |
| D5 | `freshness_status` written only by the service | ADR-0017 d |
| D6 | `supplier`/`product_supplier` created in P4 | Batch 3 |
| D7 | `forecast_result`/`alternative_suggestion`/`alert` deferred to P5/P6/P7 | ADR-0017 e |
| D8 | `pharmacy_owner`/`pharmacy_app`, two URLs, per-table grants | ADR-0016 c |
| D9 | Request transaction, `app.current_user` then `app.current_chain`, `FORCE` RLS | ADR-0016 d |

Everything else in this plan is a builder-level call and does not need approval.

## Appendix — review finding → fix

Every finding from the read-only review is addressed. "Batch" is where the fix lands.

| Finding | Fix in this revision | Batch |
|---|---|---|
| **C1** RLS inert; no role provisioning | Versioned `pharmacy_owner`/`pharmacy_app` provisioning, per-table grants, two URLs, `FORCE` RLS, role/ownership tests | 0, 1 |
| **C2** Circular tenant resolution | `app.current_user` first, membership self-select policy, then `app.current_chain`; platform admin uses the owner `chain` bootstrap policy | 1 |
| **C3** Admin exposes `User`/`Group` | Admin mounted only in `DEBUG`; `User`/`Group` unregistered; only read-only `Chain` via the `admin` alias; registry test | 1 |
| **H1** D3 cannot store the P2 issue identity | `data_quality_issue` keyed on `(issue_type, branch_code, business_date, product_code)` with nullable fields, `NULLS NOT DISTINCT`, no mandatory transaction FK | 3 |
| **H2** UUID PKs break P3 public IDs | Internal UUIDs, public P2 codes, `(chain_id, code)` uniqueness, contract/smoke unchanged | 4 |
| **H3** Q19 guard uses `_test` suffix | Guard uses pytest-django's `test_` prefix / `TEST["NAME"]`; guard tests | 0 |
| **H4** Audit insert undefined | App `SELECT, INSERT`; RLS `WITH CHECK` on actor/chain; action allow-list; no `SECURITY DEFINER`; least-privilege tests | 1, 6 |
| **H5** CI checker covers only accounts | Phase-aware checker; each batch adds its executed DB tests; synthetic-JUnit test | 0+ |
| **H6** D2 CHECK incomplete | Full return CHECK: return-only, non-negative, restocked ≤ returned, `quantity_delta = restocked` | 3 |
| **H7** D4 missing `chain_id`/effective dates | Direct `chain_id`, `(chain_id, branch, product)` unique, current only, composite FKs | 3 |
| **H8** Membership rules only in service; races | DB role/branch CHECK, composite branch FK, chain-row `FOR UPDATE`, last-admin and break-glass race tests | 1, 2 |
| **H9** Loader order includes users; owner unguarded | P2-only order (no users/memberships), management command only, `DEBUG` guard/flag, admin URL, not importable | 5 |
| **H10** Matrix covers P5/P6 actions | P4 endpoint tests + full permission-map unit test; P5/P6 add endpoint tests | 2, 7 |
| **H11** Q20 not wired into CI | `${VAR:?}` Compose, placeholder `.env.example`, CI values for all jobs incl. `docker`, README, no-literal test | 0 |
| **M1** Pooled connections / autocommit | Middleware-owned `transaction.atomic()`; `set_config(..., true)`; reuse test; outside-atomic negative test | 0, 1 |
| **M2** RLS coverage incomplete | `ENABLE` + `FORCE`, `USING` + `WITH CHECK` on every tenant table, catalogue test, DML/traversal tests | 1, 3 |
| **M3** Audit/email visibility untested | `test_only_chain_admin_reads_audit_and_other_emails`; audit `SELECT` policy | 6 |
| **M4** Anonymization collision untested | Collision test and retry; email passes the four CHECKs and uniqueness | 6 |
| **M5** Personal-data allow-list vague | Concrete field-name patterns + model scan; only `User.email`/`full_name` allowed | 6 |
| **M6** D7 deferral unrecorded | ADR-0017 e; DATABASE_DESIGN §7; no P5–P7 tables; deferred-table test | 3 |
| **M7** `AUDIT_RETENTION` has no type | `chain_lifetime` or positive integer days; validated; invalid-value test | 6 |
| **M8** `detail`/`transaction_id` mapping | P2 `detail` kept; no mandatory transaction FK; duplicate `external_ref` → issue; mapping documented | 5 |
| **M9** P3 400 vs 404 drift | Another chain's object returns 404; malformed/missing stays 400; contract test pins both | 4 |
| **L1** Batch count | Eight batches, 0–7, stated at the top and used throughout | 0 |
| **L2** Column naming | `issue_type` and `detail` kept; no `type`/`details` rename | 3 |
| **L3** UUIDv4 vs v7 | UUIDv4 chosen; index-locality trade-off documented | 0 |
| **L4** Mixed PK types | Every tenant model declares UUID explicitly; `User` bigint; explicit-PK test | 1, 3 |
