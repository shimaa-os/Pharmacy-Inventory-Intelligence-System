# ADR-0016: Database environments, roles and tenant context (Q19, Q20)

## Status
Accepted - 2026-12-11, owner decision. Closes Q19 and Q20 and decides the P4 items that the read-only
review of 2026-12-11 found open: role provisioning (C1), the circular tenant resolution (C2), the
Django admin exposure (C3), audit insertion (H4), CI test enforcement (H5), Q19's guard (H3), Q20's
CI wiring (H11), and the seed-loader path (H9). Schema shape is decided in
[ADR-0017](0017-p4-schema-shape-and-deferrals.md). This ADR records decisions only; no code is added
by it.

## Context
The review verified these facts in the repository on 2026-12-11:

- `docker-compose.yml` creates one PostgreSQL superuser, `pharmacy`, with a literal password, and
  Django connects with it (`docker-compose.yml:5-7,25-29`; `backend/config/settings.py:77`). CI does
  the same (`/.github/workflows/ci.yml:14-18,23-24,78-90`). A table owner bypasses RLS unless
  `FORCE ROW LEVEL SECURITY` is set, and a superuser always bypasses it, so the proposed RLS would
  have been inert in every environment that exists today.
- Django runs in autocommit and has no `ATOMIC_REQUESTS` (`backend/config/settings.py:46-54,75-81`).
  `SET LOCAL` outside a transaction does nothing; a transaction-local setting is required for a
  pooled connection not to leak one request's tenant into the next.
- `Membership` must be read to discover the chain, but the proposed policy returned zero rows until
  `app.current_chain` was set. Login and the first `chain_admin` bootstrap could therefore never
  resolve a tenant.
- `django.contrib.admin` is installed and mounted (`backend/config/settings.py:27`;
  `backend/config/urls.py:12`) and no app registers an `admin.py`, so Django auto-registers `User`
  and `Group`; staff could read every account email, contrary to ADR-0014.
- The application's audit insert path was undefined: an `INSERT` grant alone lets the application
  choose any actor and chain.
- `.github/scripts/check_db_tests_executed.py:20-37` requires only the eight accounts tests, so new
  RLS, grant, audit and constraint tests could be skipped while CI stayed green.
- Q19's draft guard used a `_test` **suffix**. pytest-django creates `test_pharmacy` (a `test_`
  **prefix**); implemented literally, the guard would never protect or would block everything.
- Q20's literals are in Compose, CI and `.env.example`, and the `docker` CI job runs
  `docker compose config --quiet` (`/.github/workflows/ci.yml:156-157`) without the variables that a
  fail-loudly Compose file will require.
- The seed loader was specified to run as `pharmacy_owner` but had no non-`DEBUG` guard, was not
  excluded from API imports, and its FK order included users/memberships that P2 does not emit
  (`backend/apps/datagen/generator/quality.py:52-55` lists the P2 issue columns; P2 output has no
  users file).

The owner wants a real-ready design that is exercised by the same paths in development and CI, not a
test-only role switch. The decisions below therefore make provisioning and the two connections part
of P4 batch 0, before any tenant table is created.

## Decision

### a. Q19 - environments are separate, and the guard uses pytest-django's `test_` prefix
| Environment | Database | Credentials |
|---|---|---|
| Development | local Docker Compose PostgreSQL 17, disposable volume | local `.env`, never committed; throwaway values |
| Test | a disposable `test_<name>` database created by `backend/scripts/test_db.py` with the bootstrap superuser, owned by `pharmacy_owner`, migrated and granted through `admin`; pytest reuses it | the same local test credentials; never a development or production database |
| CI | disposable `postgres:17` service container | throwaway values generated/set per job |
| Production (future) | a separate managed PostgreSQL instance (Supabase planned), decided before go-live | platform secrets; never in the repository, never shared with development or CI |

No environment shares a database or a credential with another. Tests never run against a database
that is not disposable. The guard uses `settings.DATABASES["default"]["TEST"]["NAME"]` (pytest-django's
default is `test_<NAME>`) and accepts only a name that **starts with** `test_`; a `_test` suffix is
not the rule and must not be implemented. `--reuse-db` is allowed only when the resolved name still
starts with `test_`; it never points the suite at a non-test database. A non-loopback host is refused
in development when the guard is active. `RUN_DB_CONSTRAINT_TESTS=1` remains an explicit opt-in for
the database-backed tests. The test database is created by `backend/scripts/test_db.py` with the
bootstrap superuser, not by pytest-django: neither provisioned role has `CREATEDB`. pytest reuses the
prepared database, and `backend/tests/conftest.py` overrides `django_db_setup` because
`TEST["MIGRATE"] = False` alone is not enough; section (c) records the exact bootstrap.

**Acceptance tests (batch 0):**
- `test_q19_guard_refuses_a_non_test_database` - a database named `pharmacy` is refused; one named
  `test_pharmacy` is accepted.
- `test_q19_guard_accepts_pytest_django_test_name` - the check reads `TEST["NAME"]` (or the
  connection's resolved test name), not a `_test` suffix.
- `test_no_environment_shares_credentials` - Compose, CI and `.env.example` do not reuse a value
  across the development/CI/test roles.

### b. Q20 - credentials come from fail-loudly environment variables
`docker-compose.yml` uses `${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is required}`,
`${DJANGO_SECRET_KEY:?DJANGO_SECRET_KEY is required}`, `${DATABASE_URL:?DATABASE_URL is required}`
and `${DATABASE_ADMIN_URL:?DATABASE_ADMIN_URL is required}` with **no defaults**. A missing
variable stops Compose instead of silently starting with a known password. `.env.example` documents names and placeholder syntax only (empty values or `<...>`); it
contains no usable literal. CI sets throwaway values for every job that starts PostgreSQL or renders
Compose, including the `docker` job that runs `docker compose config --quiet`. The README documents
the PowerShell setup (`Copy-Item`), the required variables, and that production secrets are platform
secrets. This does not change the production secret strategy (ADR-0015 g).

**Acceptance tests (batch 0):**
- `test_q20_compose_and_ci_have_no_literal_secrets` - scans `docker-compose.yml`,
  `.github/workflows/ci.yml`, `backend/.env.example` and the root `.env.example` for the old literals
  (`pharmacy_dev`, `change-me`, `dev-only-compose-key`, `ci-only-key`) and for a literal
  `postgres://user:password@` URL; fails on a hit.
- `test_q20_compose_fails_when_a_required_variable_is_missing` - renders Compose with one variable
  unset and asserts a non-zero exit.
- `test_q20_docker_job_sets_the_compose_variables` - the `docker` job's environment contains the
  names that Compose requires.

### c. Roles, ownership, grants and the two database URLs
Two login roles are provisioned by a versioned, idempotent script (Compose init and a CI step; the
application never runs it):

- `pharmacy_owner` - `LOGIN`, `NOSUPERUSER`, `NOBYPASSRLS`, `NOCREATEDB`, `NOCREATEROLE`; owns the
  schema and the tables, runs migrations, the seed loader and the audited platform commands. It is
  **never** the runtime API role and is not a superuser in any environment. Its only RLS exception is
  the `chain` bootstrap policy in (d), needed to create or list chains before a tenant exists.
- `pharmacy_app` - `LOGIN`, `NOSUPERUSER`, `NOBYPASSRLS`, `NOCREATEDB`, `NOCREATEROLE`; owns nothing;
  receives explicit per-table grants only (`SELECT`, `INSERT`, `UPDATE`, `DELETE` as the table
  requires; `SELECT, INSERT` only on `audit_log`). It is the only role the API uses.

Django has two database aliases:

| Alias | URL | Used by |
|---|---|---|
| `default` | `DATABASE_URL` (the `pharmacy_app` role) | API, middleware, ORM, tenant queries |
| `admin` | `DATABASE_ADMIN_URL` (the `pharmacy_owner` role) | migrations, seed loader, platform commands, read-only Chain admin in `DEBUG` |

A static allow-list test proves that no API/runtime module uses the `admin` alias. Per-table grants
are applied by an idempotent `grant_app_privileges` command after migrations; a test compares
`information_schema.role_table_grants` with the declared allow-list, so a new tenant table without a
grant fails the suite. `ALTER DEFAULT PRIVILEGES` is not used to grant future tables silently. The
app allow-list also includes `SELECT` on `django_migrations`: `runserver` reads the migration
recorder before serving, and both the Compose API and the Playwright backend use `runserver`. The app
never writes that table and never migrates; migrations remain owner-only.

**Test database bootstrap (approved 2026-12-11).** Neither role has `CREATEDB`.
`backend/scripts/test_db.py` uses the `DATABASE_BOOTSTRAP_URL` superuser (the Compose/CI `pharmacy`
role; never the API) only to create `test_<name>` owned by `pharmacy_owner`. It then runs migrations
and `grant_app_privileges` through the `admin` alias; pytest runs with `--reuse-db` and
`TEST["MIGRATE"] = False`, and `backend/tests/conftest.py` overrides `django_db_setup` to point the
connection at the prepared database instead of calling Django's `setup_databases`.
`TEST["MIGRATE"] = False` alone is not enough because pytest-django still invokes that setup path.
The roles keep their exact `NOCREATEDB` attributes, and the bootstrap superuser never serves a
request.

**Acceptance tests (batch 0):**
- `test_app_role_is_not_table_owner_and_cannot_bypass_rls` - asserts the connected role, that it owns
  no table, `rolsuper = false`, `rolbypassrls = false`, and that every tenant table has
  `relrowsecurity` and `relforcerowsecurity` true.
- `test_two_database_urls_are_distinct_and_admin_is_not_runtime` - the aliases resolve to different
  roles; the API import allow-list contains no `admin` use.
- `test_app_grants_match_the_declared_allow_list` - no table has a grant outside the list; no
  `UPDATE`/`DELETE` on `audit_log`.
- `test_provisioning_is_idempotent` - running the script and the grant command twice leaves the same
  roles and grants.

### d. Tenant context: one request transaction, user first, then chain
`TenantContextMiddleware` wraps each request in `transaction.atomic(using="default")` and, **inside**
that transaction, executes `SELECT set_config('app.current_user', <user id>, true)` for an
authenticated user. It then reads the user's active `Membership` rows; when exactly one chain is
resolved it executes `SELECT set_config('app.current_chain', <chain uuid>, true)`. The order is
mandatory: the membership policy must be readable before the chain is known. If there is no
membership, no active membership, or more than one active chain, `app.current_chain` is left unset
and every tenant policy returns zero rows; the request is not "all chains".

`ATOMIC_REQUESTS` alone is not used for this purpose: the setting must be inside the same
transaction that the view uses, so the middleware opens the transaction explicitly. This also fixes
the pooled-connection risk: `set_config(..., true)` is transaction-local and is discarded at commit
or rollback. `CONN_MAX_AGE` may be non-zero. When a Supabase/pgbouncer transaction pool is used,
`DISABLE_SERVER_SIDE_CURSORS=True` is set.

RLS rules, applied to every tenant-owned table:

- `ENABLE ROW LEVEL SECURITY` **and** `FORCE ROW LEVEL SECURITY`;
- `USING (chain_id = nullif(current_setting('app.current_chain', true), '')::uuid)` and the same
  expression as `WITH CHECK`; on `chain` the column is `id`;
- `membership` additionally has a self-select policy that is **`FOR SELECT` only** (never
  `FOR ALL`), `USING (user_id = nullif(current_setting('app.current_user', true), '')::bigint)`, so
  login and membership resolution work before a chain exists. Because it is `FOR SELECT`, its `USING`
  expression is never reused as a `WITH CHECK`; membership `INSERT`, `UPDATE` and `DELETE` are
  governed only by the tenant policy `chain_id = app.current_chain` and the table privileges;
- no setting means zero rows for `pharmacy_app` on every table. The single owner exception is the
  `chain` bootstrap policy (`SELECT`/`INSERT` for `pharmacy_owner`), which exists because the first
  chain and the platform-admin chain list precede any tenant context; `pharmacy_owner` has no such
  policy on any other tenant table and sets the context for tenant data.

**Acceptance tests (batch 1; extended in batch 3):**
- `test_membership_resolution_before_chain_context` - login resolves the active membership with
  `app.current_user` set and `app.current_chain` still unset.
- `test_rls_returns_zero_rows_without_chain_setting` - as `pharmacy_app`, every tenant table returns
  zero rows.
- `test_rls_insert_update_delete_with_check` - for every tenant table: an insert with the wrong
  `chain_id` is rejected, an update/delete cannot see another chain's row, and a relationship
  traversal cannot cross chains.
- `test_membership_self_policy_is_select_only` - as `pharmacy_app`, inserting a membership for
  `app.current_user` into a chain other than `app.current_chain` is rejected, and `pg_policies` shows
  the self policy with `cmd = 'SELECT'`.
- `test_connection_reuse_does_not_leak_chain` - two requests on one `CONN_MAX_AGE` connection see
  their own chain only; a `set_config(..., false)`/`SET LOCAL` executed outside `atomic()` is shown
  to be a no-op (negative test).
- `test_platform_admin_can_list_chains_through_the_admin_path` - the `admin` alias lists chains
  before any chain setting, and the same staff user still gets no tenant rows through `default`.
- `test_tenant_set_per_request_transaction` - the setting is present inside the view transaction and
  absent afterwards.

### e. Audit: direct insert with RLS checks, no SECURITY DEFINER function
`pharmacy_app` has `SELECT, INSERT` on `audit_log`; it has no `UPDATE` or `DELETE`. Audit rows are
written by a direct `INSERT` inside the same transaction as the action. RLS enforces:

- `WITH CHECK (chain_id = app.current_chain AND actor_id = app.current_user)`;
- a database `CHECK` allow-list on `action` (membership create/change/deactivate, alternative
  approve/reject, threshold change, stock record/adjust, chain create, first-`chain_admin` bootstrap,
  break-glass, seed load). A new action needs a migration, not a free-text value;
- `SELECT` is limited to the current chain and to an active `chain_admin` of that chain. Other
  members cannot read the audit log at the database layer either.

The actor is supplied by the session/middleware, never by the request body, and the RLS check rejects
a forged `actor_id`. A `SECURITY DEFINER` `audit_write(...)` function was considered and **rejected**:
it creates a second privilege boundary that needs `search_path` hardening and its own grant review,
while direct `INSERT` plus `WITH CHECK` plus the action allow-list is simpler and testable. The
application still constructs the diff; ADR-0015 limits it to ids, and the service tests check that.

**Acceptance tests (batch 1 for the table/grants; batch 6 for the actions):**
- `test_audit_insert_is_least_privilege` - `INSERT` succeeds; `UPDATE` and `DELETE` are denied;
  inserting another chain's `chain_id` or another user's `actor_id` is rejected by RLS.
- `test_audit_actor_comes_from_session` - a service call writes `actor_id` from the authenticated
  session; a request body cannot override it.
- `test_audit_unknown_action_rejected` - an action outside the allow-list fails the `CHECK`.
- `test_only_chain_admin_reads_audit_and_other_emails` - a non-admin member gets no audit rows and no
  other users' emails from the API; a `chain_admin` does.

### f. Django admin and the platform-admin path
Django admin is mounted only when `DEBUG` is true (`config/urls.py`); outside `DEBUG` `/admin/` is
not routed. `User` and `Group` are unregistered explicitly, and no tenant-owned model is registered.
`Chain` is the only registered model, read-only, and its queryset uses the `admin` alias; in `DEBUG`
it gives the platform admin a chain list without exposing tenant data. The first-`chain_admin`
bootstrap and break-glass are **not** admin actions: they are audited management commands so they
work with the same code path in every environment.

Platform operations (`create_chain`, `bootstrap_chain_admin`, `break_glass`, `list_chains`) run with
`DATABASE_ADMIN_URL`, take `--actor <user id>`, and refuse unless the actor is an active staff user.
Every command executes `SELECT set_config('app.current_user', <actor id>, true)` inside its
transaction before writing an audit row; the audit `WITH CHECK` compares `actor_id` to that setting,
so a command without a valid actor cannot write its audit row. Each command writes exactly one audit
row. `break_glass` is allowed only when no active `chain_admin`
membership with an active user exists for the chain; it locks the chain row with
`SELECT ... FOR UPDATE`, checks again, replaces the membership, and audits. The first-`chain_admin`
bootstrap uses the same lock and refuses when an active `chain_admin` already exists. A staff flag
never widens tenant scope: a staff user with no membership gets no tenant rows through `default`.

**Acceptance tests (batch 1 for admin; batch 2 for commands):**
- `test_admin_registry_has_only_chain_no_user_group_no_tenant_models` - `admin.site._registry`
  contains `Chain` only; `User`, `Group`, `Branch`, catalog and inventory models are absent.
- `test_admin_is_not_mounted_outside_debug` - with `DEBUG=False`, `/admin/` is 404.
- `test_staff_without_membership_gets_no_tenant_data` - the staff user is denied on every tenant
  endpoint and on the admin Chain queryset when no context is set.
- `test_platform_admin_can_list_chains_through_the_admin_path` (also listed in (d)).
- `test_platform_commands_require_an_active_staff_actor` - a non-staff, inactive or missing actor is
  refused and writes no audit row; with a valid actor, the command sets `app.current_user` to that
  actor and the written audit row's `actor_id` equals it.
- `test_bootstrap_chain_admin_refuses_when_one_exists` and
  `test_break_glass_refuses_when_an_active_chain_admin_exists`.

### g. Seed loader: management command only, admin URL, P2 output only
`load_synthetic_data` is a management command. It uses the `admin` alias, takes `--actor <user id>`,
refuses unless the actor is an active staff user (the same refusal rules as the platform commands),
refuses to run when `DEBUG` is false unless `--allow-non-debug` is passed explicitly, and is not
importable by API code (the existing AST allow-list is extended; only the management command imports
it). It loads **only** P2 output, in this order: chains, branches, ingredients, products, product
ingredients, suppliers, product suppliers, assortment, branch reporting days, transactions,
snapshots, data-quality issues.
It does not create users or memberships: the development user and memberships come from the
development/bootstrap commands, not from P2. It executes
`SELECT set_config('app.current_user', <actor id>, true)` in the load transaction before writing the
first audit row, then sets `app.current_chain` per chain while loading, and refuses a row whose
branch, product or supplier belongs to another chain. It is idempotent on the P2
business keys (chain code, branch code, product SKU, `external_ref`, snapshot pair, issue identity)
and reconciles counts with the P2 report. A duplicate P2 transaction is recorded as a
`data_quality_issue` and does not violate the ledger's idempotency key.

**Acceptance tests (batch 5):**
- `test_seed_loader_is_not_importable_by_the_api` - AST/import allow-list.
- `test_seed_loader_refuses_non_debug_without_flag` - `DEBUG=False` raises `CommandError`; the flag
  allows it only with an explicit warning.
- `test_loader_is_idempotent` - loading the same fixture twice gives identical counts and no
  duplicates.
- `test_loader_rejects_cross_chain_references` - a branch/product/supplier from another chain fails
  before insert.
- `test_seed_loader_requires_an_active_staff_actor` - a missing, non-staff or inactive actor is
  refused before any data is written; with a valid actor, `app.current_user` equals the actor and the
  seed-load audit row's `actor_id` matches.
- `test_loader_uses_the_admin_alias` - the loader connection is `pharmacy_owner`, not
  `pharmacy_app`.

## Alternatives
- **One superuser for everything (the current state).** Rejected: RLS is inert and a compromised API
  process can change the schema and bypass every policy.
- **`SET ROLE` in tests only.** Rejected: it proves a test-only path; production would still run as
  the owner.
- **A `SECURITY DEFINER` audit function.** Rejected in (e): extra privilege surface for no gain over
  direct `INSERT` plus `WITH CHECK`.
- **`BYPASSRLS` for the loader.** Rejected: the owner is not a runtime role, but it must not have a
  blanket bypass; it sets the chain context, with the `chain` bootstrap exception only.
- **`ATOMIC_REQUESTS` alone.** Rejected: the context setting can land outside the view's atomic block;
  the middleware opens the transaction itself.
- **A `_test` suffix guard.** Rejected: pytest-django uses `test_<name>`; the suffix rule is wrong.
- **Keep literals in Compose/CI.** Rejected: Q20 and the review require fail-loudly variables and no
  shared credentials.
- **Auto-register `User`/`Group` and rely on staff discipline.** Rejected: it exposes every account
  email and contradicts ADR-0014.
- **Load users/memberships from P2.** Rejected: P2 emits no user file; users are created by the
  development/bootstrap commands.

## Consequences
- Batch 0 becomes provisioning + environment work, not only two ADRs; no tenant table is created
  before the roles, the two URLs and the guard exist.
- Every later migration must add its per-table grants and its RLS policies in the same batch; a new
  tenant table without `ENABLE` + `FORCE` RLS or without a grant fails the batch's tests.
- The middleware's explicit `transaction.atomic()` is the only place that sets tenant context; a
  view that bypasses it sees zero rows, which is the intended fail-closed behavior.
- The `chain` bootstrap policy is the one documented owner exception; it is covered by a test and
  does not apply to `pharmacy_app`.
- The CI checker is phase-aware: each completed batch adds its own executed database test names to
  `PHASES` in the same commit, and the union is required. A missing, skipped or failed required test
  fails the job. Any test in a required module skipped for the database-gate reason fails even if its
  name is not on the required list.
- Django admin is a development-only chain list; platform writes are audited commands, so they have
  the same path in every environment.
- Q19 and Q20 are closed. Q16 parts 2 and 3 remain OPEN; ADR-0015's cross-border hosting risk remains
  OPEN and is not changed by this ADR.
- The nine remaining review tests (identifiers, returns, issues, membership races, permission split,
  anonymization, retention, logging, freshness writer) are in
  [ADR-0017](0017-p4-schema-shape-and-deferrals.md).
