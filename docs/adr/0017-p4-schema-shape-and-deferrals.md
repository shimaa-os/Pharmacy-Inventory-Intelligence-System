# ADR-0017: P4 schema shape and deferrals

## Status
Accepted - 2026-12-11, owner decision. Records the P4 schema shape that the read-only review of
2026-12-11 required: the public-identifier decision (H2/M9), the full return-condition CHECK (H6),
the P2-compatible data-quality issue (H1/M8), assortment with `chain_id` (H7), the recorded P5-P7
deferral (M6/D7), the membership DB guards and races (H8), the split between P4 and later permission
tests (H10), and the ADR-0015 details (M4/M7). It decides no P5, P6 or P7 logic. The role,
environment and tenant-context decisions are in
[ADR-0016](0016-database-environments-roles-and-tenant-context.md).

## Context
P2 emits business codes (`chain-01`, `branch-01-01`, `prod-01-0001`, ...) that the P3 API and the
Playwright smoke test already use (`frontend/e2e/smoke.spec.ts:13,43`). The P3 plan deliberately kept
product ids opaque and left permanent keys to P4 (`docs/design/P3_IMPLEMENTATION_PLAN.md:101-102`).
The review found that the draft's UUID primary keys would silently change those public identifiers,
that the draft return CHECK did not constrain `type`, nullability, non-negativity or
`quantity_delta`, and that the draft issue table could not store P2's `product_id` or empty fields
(`backend/apps/datagen/generator/quality.py:52-68`). P2 also emits `chain_id` in the assortment
(`backend/apps/datagen/generator/assortment.py:20-25`) and explicit `returned_units`/`restocked_units`
(`backend/apps/datagen/generator/branch.py:29-41`; ADR-0011 decisions 1-2). The simulation's return
adds only the restocked units (`backend/apps/datagen/generator/simulation.py:34-38`). The roadmap's
P4 acceptance said "each role's allowed/denied actions tested", but ADR-0014's matrix includes
replenishment suggestions (P5) and alternatives (P6), whose endpoints do not exist in P4.

## Decision

### a. Identifiers: UUID internal keys, unchanged P2 public codes
Tenant-owned tables use `UUIDField(primary_key=True)` (UUIDv4) internally. `User` keeps its
`BigAutoField` (ADR-0004). Every tenant model declares the UUID field explicitly; a model that
inherits the project default `BigAutoField` by accident fails a test. Indexes and foreign keys use the
UUID keys. UUIDv4 is chosen over UUIDv7: at the MVP's write volume the random distribution is
acceptable, and v7's time-ordered locality is a future optimization, not a P4 requirement. This
trade-off is recorded because changing a primary-key type after data exists is a rewrite.

Public identifiers stay the P2 business codes, scoped per chain:

| Entity | Internal key | Public code (P3 contract) |
|---|---|---|
| Chain | `id uuid` | `chain.code` = P2 `chain_id` (`chain-01`) |
| Branch | `id uuid` | `branch.code` = P2 `branch_id` (`branch-01-01`) |
| Product | `id uuid` | `product.code` = P2 `product_id` (`prod-01-0001`) |
| Supplier | `id uuid` | `supplier.code` = P2 `supplier_id` (`sup-01-01`) |

`UNIQUE(chain_id, code)` on branch/product/supplier; `chain.code` is unique. The API resolves the
current chain plus the public code; it never accepts a chain from the request. Internal UUIDs are not
exposed by the P3 endpoints. The P3 response shapes and identifier values are unchanged, so the
frontend route `branches/[branchId]` and the smoke test's `branch-01-01` stay valid.

One status code changes deliberately: an object that exists in another chain returns **404**, not the
P3 400, because the caller must not learn that it exists. A malformed or missing parameter remains
400. The contract test pins both cases. This is the only P3 contract change.

**Acceptance tests (batch 4):**
- `test_public_identifier_strategy` - branch and product URLs/filters use the P2 codes; the response
  fields are unchanged; an internal UUID is not required by the contract.
- `test_other_chain_object_returns_404` - a guessed code of another chain returns 404 with no data;
  a malformed code returns 400.
- `test_tenant_models_declare_uuid_primary_keys` - every tenant model has an explicit UUID PK; `User`
  remains bigint.

### b. Return condition: two nullable columns with the full CHECK
`inventory_transaction` keeps the signed `quantity_delta` (the stock effect) and adds nullable
`returned_units` and `restocked_units`:

```sql
CHECK (
  (type = 'return'
   AND returned_units IS NOT NULL
   AND restocked_units IS NOT NULL
   AND returned_units >= 0
   AND restocked_units >= 0
   AND restocked_units <= returned_units
   AND quantity_delta = restocked_units)
  OR
  (type <> 'return'
   AND returned_units IS NULL
   AND restocked_units IS NULL)
)
```

So a return row always carries both columns, never carries a negative value, never restocks more than
was returned, and its stock effect equals the restocked units. A non-return row carries neither
column. The demand signal still uses all `returned_units` (Q12, ADR-0011 decision 2); the ledger's
inventory effect uses `restocked_units`. P2 already emits exactly these columns
(`backend/apps/datagen/generator/branch.py:29-41`), so the loader needs no transformation.

**Acceptance tests (batch 3):**
- `test_return_quantity_delta_matches_restocked` - a return with `quantity_delta !=
  restocked_units` is rejected.
- `test_return_columns_only_on_return` - both columns null on a sale/receipt/adjustment; both set on
  a return; one set and the other null is rejected.
- `test_return_units_are_non_negative_and_bounded` - negative values and `restocked > returned` are
  rejected; equal values and zero are accepted.

### c. `data_quality_issue` uses the P2 issue identity
The table stores the P2 identity, not a mandatory transaction foreign key:

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `chain_id` | uuid NOT NULL | tenant key; set by the loader from the dataset |
| `issue_type` | text NOT NULL | P2 `issue_type` (kept, not renamed to `type`) |
| `branch_code` | text NULL | P2 `branch_id`; empty normalizes to NULL |
| `business_date` | date NULL | P2 `business_date`; empty normalizes to NULL |
| `product_code` | text NULL | P2 `product_id`; empty normalizes to NULL, and an unknown code is allowed because it is the defect |
| `detail` | text NOT NULL DEFAULT '' | P2 `detail`; kept alongside, not renamed to `details` |
| `external_ref` | text NULL | optional link to a ledger row when one exists; **not** a mandatory FK |
| `created_at` | timestamptz NOT NULL | load time |

`UNIQUE(chain_id, issue_type, branch_code, business_date, product_code)` with
`NULLS NOT DISTINCT` (PostgreSQL 15+; target 17), so two issues that differ only by an empty field
dedupe. `branch_code` and `product_code` are P2 codes, not foreign keys: a P2 issue may name an
unknown product or an empty value, and an FK would reject the defect the system is meant to record.
The loader validates the chain and normalizes empty strings to NULL; it does not invent a
`transaction_id`. A duplicate P2 transaction is recorded here (for example `duplicate_transaction`
with the `external_ref` in `detail`) instead of violating the ledger's idempotency key. P2 issue types
are validated by the loader against the generator's set; the table does not freeze that set in a
`CHECK`, so P5/P7 detectors can add a type without rewriting the P2 contract.

**Acceptance tests (batch 3; round-trip in batch 5):**
- `test_p2_issue_identity_round_trip` - every issue type in the fixture, including rows with empty
  `branch_id`/`business_date`/`product_id`, loads and reads back with the same identity.
- `test_issue_identity_dedupes_with_nulls` - two rows with the same identity and NULL/empty fields
  produce one row under `NULLS NOT DISTINCT`.
- `test_issue_product_code_may_be_unknown` - an `unknown_product_code` issue is stored, not rejected
  by a foreign key.

### d. Assortment has `chain_id` and stores the current period only
`assortment(id uuid, chain_id uuid, branch_id uuid, product_id uuid, tier text)` with:

- `UNIQUE(chain_id, branch_id, product_id)`;
- `chain_id` present directly, so RLS is the same simple `chain_id = app.current_chain` policy as
  every other tenant table;
- composite FKs `(chain_id, branch_id)` and `(chain_id, product_id)` to the parent tables, so a row
  cannot mix chains;
- `tier` in `core|regular|tail` (P2's values).

Only the current assortment is stored. P2 fixes it for the whole period (ADR-0011 decision 6), and
P5 treats a missing row as "not carried". `valid_from`/`valid_to` are **not** added in P4; if a real
assortment history is needed later, it is a new ADR and migration. The snapshot's
`freshness_status` remains a stored derived value written only by the service; no other writer is
allowed, and a test scans the write paths.

**Acceptance tests (batch 3; freshness in batch 4):**
- `test_assortment_chain_id_is_direct_and_matches_parents` - a cross-chain branch/product pair is
  rejected; RLS filters by `assortment.chain_id` without a join.
- `test_assortment_unique_pair_and_current_only` - a duplicate pair is rejected; the model has no
  effective-date columns.
- `test_freshness_status_is_written_only_by_the_service` - an ORM/API scan finds no other writer; a
  direct update path is rejected or absent.

### e. P5-P7 tables are deferred, not created empty
P4 creates only the tables it loads or tests. The following stay in their own phases and are added by
that phase's migration and ADR:

| Table | Phase | Reason |
|---|---|---|
| `forecast_result` | P5 | no forecasting logic or data in P4 |
| `alternative_suggestion` | P6 | no matching or review workflow in P4 |
| `alert` | P7 | no alert rules or acknowledgement in P4 |

`batch` remains a future table (DATABASE_DESIGN section 2); `inventory_transaction.batch_id` stays
nullable and reserved. `DATABASE_DESIGN.md` section 7 is updated to record these deferrals so P4
sign-off does not claim a schema P4 did not create.

**Acceptance tests (batch 3):**
- `test_deferred_tables_do_not_exist_in_p4` - the migration state contains no `forecast_result`,
  `alternative_suggestion` or `alert` table.
- `test_p4_creates_only_loaded_or_tested_tables` - each P4 table has a loader or a P4 test.

### f. Membership DB guards and the two races
`membership` has:

- `UNIQUE(user_id, chain_id, branch_id, role)` with `NULLS NOT DISTINCT`;
- `CHECK(role IN ('chain_admin','purchasing_manager','branch_manager','pharmacist','analyst'))`;
- `CHECK((role IN ('branch_manager','pharmacist') AND branch_id IS NOT NULL) OR
  (role IN ('chain_admin','purchasing_manager','analyst') AND branch_id IS NULL))`;
- a composite FK `(chain_id, branch_id)` to `branch(chain_id, id)` (branch gets
  `UNIQUE(chain_id, id)`), so a membership cannot point at another chain's branch; a null branch is
  allowed only for the chain-wide roles by the CHECK above.

The "one active chain per user" rule (Q3) stays a service-level MVP rule plus a test: a partial
unique index cannot express "all active rows share one chain" without a trigger, and the owner has
not asked for a trigger. The self-membership rule, last-admin rule and break-glass rule are
service-level but race-safe:

- every change locks the chain row with `SELECT ... FOR UPDATE` inside the same transaction;
- the last-admin check counts active `chain_admin` memberships whose user is also active; a demotion
  or deactivation is refused when the count would reach zero;
- break-glass is allowed only when that count is zero; it uses the same lock, so two concurrent
  break-glass commands cannot both succeed;
- "no active `chain_admin` can act" is defined as "no active `chain_admin` membership with an active
  user exists", not as a judgement about availability.

**Acceptance tests (batch 2):**
- `test_membership_db_checks` - duplicate with null branch, wrong role/branch combination, and a
  branch from another chain are rejected at the database.
- `test_last_chain_admin_race` - two concurrent demotions of the last two admins: one succeeds, the
  other is refused; the chain never reaches zero.
- `test_break_glass_race` - two concurrent break-glass commands: one succeeds, the other is refused;
  exactly one audit row is written.
- `test_deactivated_user_cannot_authenticate` - an inactive user cannot log in; the id and audit rows
  remain.

### g. P4 tests its own endpoints; P5/P6 add theirs
P4 tests the endpoints that exist: auth (`csrf`, `login`, `logout`, `me`), branches, products,
snapshots, the admin path and the loader. It also unit-tests the **full** permission map: every
`(role, scope, action)` cell of ADR-0014 returns the decided allow/deny, including the P5
replenishment and P6 alternative actions as policy-only decisions. P5 and P6 add endpoint tests for
their actions when the endpoints exist; they do not re-test the map. The cross-tenant leakage suite
covers auth endpoints, the admin path and the loader, not only the tenant list endpoints. The
roadmap's P4 acceptance wording is aligned to this split.

**Acceptance tests (batch 2; leakage extended in batch 4):**
- `test_permission_map_matches_adr_0014` - all role/action cells, including branch scope and the
  `branch_manager` in A / `pharmacist` in B case.
- `test_p4_endpoints_allowed_and_denied_per_role` - each P4 endpoint has an allowed and a denied
  request per role.
- `test_leakage_suite_covers_auth_admin_and_loader` - the suite enumerates those paths.

### h. ADR-0015 details: retention type and anonymization collision
`AUDIT_RETENTION` is typed: either the literal `chain_lifetime` or a positive integer number of days.
`LOG_RETENTION_DAYS` is a positive integer (default 90). Both are validated at start-up and by
`manage.py check`; an invalid value raises `ImproperlyConfigured` and no request is served. The
anonymized email is deterministic but checked for collision: it is lower-case printable ASCII,
syntactically valid, at most 254 characters, passes all four `User` database CHECKs, and is unique
under both the case-sensitive and `Lower(email)` unique indexes. The anonymizer tries
`deleted-<user id>@example.invalid`; if that is taken, it appends a short random suffix and retries
inside a transaction. `full_name` becomes a non-identifying value; the user is deactivated; the id
and audit rows remain. Logs on validation and exception paths are covered by the same no-PII rule:
a serializer error, an `IntegrityError` or an `ImproperlyConfigured` must not print an email, full
name, password, session id, CSRF token or authentication request body.

**Acceptance tests (batch 6):**
- `test_anonymized_email_does_not_collide` - a pre-existing candidate forces a different value; the
  result passes the email CHECKs and is unique.
- `test_retention_settings_reject_invalid_values` - zero, negative, unknown strings and a missing
  value are refused; `chain_lifetime` and a positive integer are accepted.
- `test_logs_contain_no_pii_on_validation_and_exception_paths` - log capture around serializer
  validation, a database integrity error and a start-up error contains no PII.
- `test_deactivated_user_cannot_authenticate` (also listed in (f)) - the deactivation path keeps the
  audit trail.

## Alternatives
- **Expose UUIDs as the public ids.** Rejected: it breaks the P3 contract, the `[branchId]` route and
  the pinned smoke test, and forces a frontend/fixture migration for no MVP benefit.
- **Keep the draft return CHECK.** Rejected: it allows a sale with return columns, negative units and
  a `quantity_delta` that disagrees with the restocked units.
- **Key the issue table on `transaction_id`.** Rejected: P2 has no transaction id and issues can
  concern a product, a branch or a date; the identity is `(issue_type, branch, date, product)`.
- **Add `valid_from`/`valid_to` to assortment now.** Rejected: P2 is fixed for the period and P4 has
  no history requirement; a future history table is a new decision.
- **Create empty P5-P7 tables now.** Rejected: it is speculative schema and makes P4 sign-off claim
  more than P4 tests.
- **Enforce last-admin with a trigger.** Not chosen: the service plus `FOR UPDATE` is testable and
  sufficient for the MVP; a trigger is a new migration and a new failure mode.
- **Test P5/P6 actions against endpoints in P4.** Rejected: the endpoints do not exist; the
  permission map is unit-tested now and the endpoints are tested in their phases.
- **Use a fixed anonymized email.** Rejected: it can collide with a real account and is not unique.

## Consequences
- The P3 frontend contract, route and smoke test stay valid; the only API change is 404 for another
  tenant's object, pinned by a contract test.
- The ledger stores the P2 return columns directly; P5 reuses `returned_units` for net demand and
  `restocked_units` for the stock effect.
- The loader can store every P2 defect, including unknown products, empty fields and duplicates,
  without inventing relations P2 does not have.
- P5/P6/P7 add their own tables and endpoint tests; P4 does not create empty tables.
- Membership has database-level role/branch/chain guards; the last-admin and break-glass races are
  serialized by the chain row lock and tested with concurrent transactions.
- ADR-0015's retention and anonymization rules now have a concrete type and a collision test; its
  cross-border hosting risk remains OPEN.
- The P4 plan assigns every review test to a batch; the appendix there maps each review finding to
  its fix.
