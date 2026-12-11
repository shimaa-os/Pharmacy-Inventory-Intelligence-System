# DESIGN — `accounts.User` and tenant membership

Status: **Decisions in §1 were approved by the owner on 2026-11-17 (in chat).** They are recorded here
and formalized in ADR-0001 to ADR-0004 (`docs/adr/`). Everything not listed under "Approved decisions" remains
PROVISIONAL (see OPEN_QUESTIONS.md).

**Migration and verification status (as of CI run 44167125574):**
- `accounts.0001_initial` is **generated** (`backend/apps/accounts/migrations/0001_initial.py`). Its SQL was first rendered and reviewed offline.
- **Verified on PostgreSQL 17 in disposable CI infrastructure only:** GitHub Actions run 44167125574 (commit 2368dee) applied the migration to a disposable `postgres:17` GitHub Actions service container and executed **all 16 PostgreSQL constraint tests** (7 test functions, including all 10 cases of the bypass-write-path test) successfully. pytest: 154 passed, 0 skipped. The CI checker printed `OK: every required PostgreSQL constraint test was executed.`
- **NOT verified:** a local PostgreSQL, Docker (`docker compose up` has not been run), Supabase, or any production database; the migration has **not been applied** to any of them. Behaviour on other PostgreSQL versions or locale/collation configurations was **not** verified.

## 1. Approved decisions

| Ref | Decision |
|---|---|
| Q17 | **Option (c):** `User` is a global identity with **no tenant fields**. A user's link to a chain/branch exists only through `Membership` (implemented in P4). |
| Q18 | Email is the login identifier and is **unique system-wide, case-insensitively**, enforced in the database. |
| ID type | `User.id` is `bigint` (`BigAutoField`). |
| Deliverable | Design document + `User` model code + `AUTH_USER_MODEL`, **without migrations** at that step (the initial migration was generated later, in P1 remediation step A1). `Membership` code is deferred to P4. |
| Hardening | Single normalization function; empty/`None` emails rejected; `create_user` validates format and length; DB `CHECK` constraints for non-empty and lower-case email. |
| Email charset (prototype) | **Printable ASCII only** (`!`..`~`, 94 characters). Normalization order: NFKC → strip → lower-case → NFKC → ASCII validation. Internationalized domains are **deferred** (Q21): they must be entered explicitly as IDNA/Punycode (`xn--…`). Enforced in `UserManager`, `clean()`, `save()` **and** by a database constraint. |

Still OPEN: Q3 (may a user belong to several chains?) — the schema allows it, the MVP forbids it (see §4,
constraint 3); Q2 (final role list); Q21 (internationalized emails, deferred to P9); whether email
verification / password reset are needed in the prototype.

## 2. Why a custom User now
`AUTH_USER_MODEL` must be set before the first `migrate` of any app; swapping it afterwards is very costly.
`Membership` is an ordinary table and can be added later with a normal migration.

## 3. `accounts.User` (implemented in code; initial migration generated; verified on PostgreSQL 17 in CI only)
| Field | Definition | Notes |
|---|---|---|
| `id` | `BigAutoField(primary_key=True)` | approved: bigint |
| `email` | `EmailField(max_length=254, unique=True)` | normalized and ASCII-validated (§3.2); `USERNAME_FIELD` |
| `full_name` | `CharField(max_length=150, blank=True)` | |
| `is_active` | `BooleanField(default=True)` | Django's `ModelBackend.user_can_authenticate` refuses inactive users (Django behaviour, not custom code) |
| `is_staff` | `BooleanField(default=False)` | Django admin access only; **grants no access to tenant data** |
| `date_joined` | `DateTimeField(auto_now_add=True)` | |
| `password`, `last_login`, `is_superuser` | from `AbstractBaseUser` / `PermissionsMixin` | |

**No** `chain`, `branch`, `role`, or tenant column exists on `User` (guarded by a test).

### 3.1 Constraints (declared; PostgreSQL enforces them only once a migration is applied)
1. `email` `unique=True` — case-sensitive unique index. Required because Django's system check `auth.E003`
   demands the `USERNAME_FIELD` be unique; an expression-based constraint does not satisfy it.
2. `UniqueConstraint(Lower("email"), name="accounts_user_email_ci_unique")` — case-insensitive uniqueness.
   Kept as defence in depth (with constraints 4–5 it is logically implied, but costs only one index).
3. `CheckConstraint(~Q(email=""), name="accounts_user_email_not_empty")` — a plain unique index would allow
   exactly one empty email. (Logically implied by constraint 5 as well; kept for a clearer error name.)
4. `CheckConstraint(Q(email=Lower("email")), name="accounts_user_email_is_lowercase")` — the stored value must
   already be lower-case, so write paths that skip `save()` fail loudly. Trade-off: `loaddata` of fixtures with
   upper-case emails fails.
5. `CheckConstraint(TRANSLATE("email", <94 printable ASCII>, '') = '', name="accounts_user_email_printable_ascii")`
   — the email may contain nothing but printable ASCII (no non-ASCII, spaces or control characters).

**Generated SQL** (rendered offline by Django's PostgreSQL schema editor with connections disabled; the
`E'…'` literal was decoded and compared character-by-character with the 94-character constant):
```sql
CREATE UNIQUE INDEX "accounts_user_email_ci_unique" ON "accounts_user" ((LOWER("email")));
ALTER TABLE "accounts_user" ADD CONSTRAINT "accounts_user_email_not_empty"
    CHECK (NOT ("email" = ''));
ALTER TABLE "accounts_user" ADD CONSTRAINT "accounts_user_email_is_lowercase"
    CHECK ("email" = (LOWER("email")));
ALTER TABLE "accounts_user" ADD CONSTRAINT "accounts_user_email_printable_ascii"
    CHECK (TRANSLATE("email",  E'!"#$%&''()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~', '') = '');
-- column: "email" varchar(254) NOT NULL UNIQUE
```
The literal contains a lone `%`. This is safe: Django 5.2 executes `add_constraint` with `params=None` and
`CREATE TABLE` with `params or None` (verified in the installed Django source), and an offline test showed
psycopg 3 rejects a lone `%` only when parameters are passed as `()`.

### 3.1.1 Why not a regex such as `^[\x21-\x7e]+$` (review result)
What the PostgreSQL 17 documentation (section 9.7.3) says, and what it does not:
- Escapes such as `\x21` **are** valid inside bracket expressions of AREs; `\x` consumes **any number** of hex
  digits. For values above 127 the meaning depends on the database encoding.
- Ranges in bracket expressions are defined "in the collating sequence", and the docs warn:
  *"Ranges are very collating-sequence-dependent, so portable programs should avoid relying on them."*
  **The documentation does not say that ranges are code-point based**, so a regex range is not a documented
  guarantee. (I believe the engine uses code-point order, but that is not documented. In CI run 44167125574 the informational probe of this regex behaved as expected for its 9 sample values on that PostgreSQL 17 container; that is one configuration and does not make range semantics a documented guarantee.)
- `^`/`$` anchor to the string by default (non-newline-sensitive). Character classes such as `[[:alpha:]]`
  depend on the collation / `LC_CTYPE`. The pattern-matching operators do not support nondeterministic
  collations.

Conclusion: the regex is probably fine but **not provably deterministic from the documentation**, so it is not
used. `TRANSLATE(email, <allowed set>, '') = ''` compares characters one by one: **no regex engine, no ranges,
no character classes, no collation or locale involved.**

Assumptions of the `TRANSLATE` constraint (to be confirmed by the DB-backed tests, §6; status after CI run 44167125574 is noted below the list):
1. `translate()` deletes every character of `from` that has no counterpart in `to` (`to` is empty).
2. The column uses a **deterministic** collation (the default) so `= ''` is an exact comparison.
3. The server encoding is valid for the stored data; with UTF8 (expected) each character is a code point.
   Under any encoding a non-ASCII character is not in the 94-character set and is therefore rejected.
4. PostgreSQL text cannot contain NUL, so NUL needs no explicit handling.
5. `translate()` and `lower()` are IMMUTABLE, as required for CHECK constraints and expression indexes.

Effect on `LOWER()` caveats: with ASCII-only, lower-case-only data, `LOWER()` in constraints 2 and 4 only ever
sees ASCII lower-case characters, which no collation changes. (Locale-specific upper-casing, e.g. Turkish `i`/`I`,
only affects the symmetric `UPPER(email) = UPPER(param)` used by `iexact`, which stays consistent on both sides.)
This reasoning is not covered by a test and was not verified for other locales or collations.

Status after CI run 44167125574 (PostgreSQL 17 service container, default configuration of that image): assumptions 1 and 3 are asserted directly by tests (the `TRANSLATE` expression agrees with the Python rule for every probed code point; `server_encoding` is UTF8). The migration applying and the constraints rejecting and accepting the expected values is consistent with assumptions 2 and 5, but they are not individually asserted. Assumption 4 is not tested. None of this was verified on other PostgreSQL versions or locale/collation configurations.

### 3.2 Application-level rules
- **One normalization function** (`normalize_email`): NFKC → strip → lower-case → NFKC; idempotent; `None` → `""`.
  Fullwidth characters (including `＠` and `．`) fold to ASCII and are then accepted; the Kelvin sign folds to `k`.
- **One character validator** (`validate_email_characters`) on the normalized value:
  non-ASCII → `ValidationError(code="email_not_ascii")` with a message telling the user to enter IDNA/Punycode;
  spaces / control characters → `ValidationError(code="email_invalid_characters")`. The allowed set is the same
  `PRINTABLE_ASCII` constant that the database constraint uses.
- `UserManager.create_user/create_superuser`, `User.clean_fields()`, `User.clean()` and `User.save()` all apply it:
  | Entry point | Empty / `None` | Non-ASCII / space / control | Bad format / > 254 chars |
  |---|---|---|---|
  | `create_user`, `create_superuser` | `ValueError` | `ValidationError` | `ValidationError` |
  | `User.save()` | `ValueError` | `ValidationError` | format **not checked** (see §3.2.2); > 254 chars: `ValidationError` (since F14, also enforced by `varchar(254)`) |
  | `User.clean_fields()` (first step of `full_clean()`) | normalized first; an empty value is then reported as a blank field | normalized first; non-ASCII local parts fail the Django field validator (a non-ASCII *domain* is reported later by `clean()`) | checked by the field validators after normalization (§3.2.3) |
  | `User.clean()` | left `""` (reported by `full_clean` field validation) | `ValidationError` | not checked by `clean()` itself; checked by `full_clean()` / `clean_fields()` (see §3.2.2) |
- `get_by_natural_key` looks up with an **exact match** on the normalized value (used by Django's `ModelBackend`). Stored emails are already lower-case, so this equals a case-insensitive match and can use the unique index on `email` (from `unique=True`; audit F13; `email__iexact` compared `UPPER()` and could not).
- Exception contract of `save()` (audit F14): `ValueError` only for a missing (empty) email, as in `create_user`; `ValidationError` for an over-length email or one with characters outside printable ASCII. Email syntax is not checked by `save()`.
- `create_superuser` requires `is_staff=True` and `is_superuser=True`.
- Passwords use Django's hashers and the validators already in settings. No custom crypto.
- `PermissionsMixin` brings Django `groups`/`user_permissions`. **They are not the RBAC mechanism**;
  authorization will be `Membership.role` + scope.

### 3.2.1 Punycode domains — expected behaviour
- `user@xn--bcher-kva.de` (and `USER@XN--BCHER-KVA.DE`) is **accepted**, stored lower-cased and **verbatim**.
- `user@bücher.de` is **rejected** with a message pointing to the Punycode form. Nothing is converted or
  decoded automatically (Python's built-in `idna` codec implements the obsolete IDNA 2003; a correct converter
  needs a new dependency — deferred to P9).
- The Unicode and Punycode spellings are different strings; only the Punycode one can be created.
- Only ASCII syntax is checked. We do **not** verify that an `xn--` label is valid Punycode/IDNA 2008, and we do
  **not** detect homograph domains (the Punycode form of a look-alike domain is accepted).
- The local part (before `@`) must be ASCII: `validate_email` and the character rule both reject non-ASCII.

### 3.2.2 Email *syntax* validation — which layer is responsible (known limitation)
Verified offline (no database): a direct `User(email=...).save()` checks only **non-empty + normalization +
printable-ASCII charset + length (≤ 254, since F14)**. It does **not** check email syntax. `user@@example.com` consists solely of
printable ASCII, is already lower-case and non-empty, so it passes `save()` **and all four database
constraints**; it can therefore be **stored** through `save()`, `bulk_create()`, `QuerySet.update()` and raw SQL.
The same holds for `user@example..com`, `.user@example.com`, `user@example`, `user@`, `@example.com`,
`no-at-sign` and `a@b@c.com`.

| Layer | Syntax (`validate_email`) | Length > 254 | Status |
|---|---|---|---|
| `create_user` / `create_superuser` (`prepare_email`) | yes | yes (`ValidationError`) | the supported way to create accounts |
| `full_clean()` / `clean_fields()` (Django `EmailField` validator; normalizes first since F4, §3.2.3) | yes | yes (`max_length`) | **must** be used by every API/UI that creates or edits emails (P3/P4); forms and serializers need their own early normalization (§3.2.3) |
| `User.clean()` on its own | no | no | only normalization + charset |
| `User.save()` | **no** | yes (`ValidationError`, since F14; the database `varchar(254)` is the second line) | syntax intentionally not checked, see below |
| Database constraints | **no** | yes (`varchar(254)`) | no syntax `CHECK` is planned (an RFC-grade pattern is large and regex semantics were rejected for portability, §3.1.1) |

Why `save()` does not check syntax: Django's convention is that `save()` does not validate (that is
`full_clean()`'s job); validating there would still be bypassed by `bulk_create`, `update()`, `loaddata` and raw
SQL, so it would not be a guarantee, only a false sense of one.

Rules that follow: accounts are created only through `User.objects.create_user/create_superuser` or a service
that calls `prepare_email`; the API layer must run field validation; tests/fixtures that call `save()` directly
must use well-formed emails. Options considered but **not implemented** (to be decided in P4): (A) keep as is
and rely on the layers above; (B) call `validate_email` in `save()` (the length check was added in F14); (C) a single account
service (`create_account`) used by the API. Current recommendation: A now, C in P4; B adds little protection.
A characterization test pins the current behaviour so that any future change is deliberate.

### 3.2.3 `full_clean()` / `clean_fields()` normalize first (audit F4)
Django runs `clean_fields()` (field validators) **before** `clean()`. Originally only `clean()` normalized, so
`full_clean()` rejected input that `create_user()` accepts (surrounding whitespace, NBSP, fullwidth or
compatibility characters; upper-case stayed upper-case until `clean()` ran).
- `User.clean_fields(exclude=None)` now calls `normalize_email` on `self.email` **before** `super().clean_fields()`.
  The normalization helper and policy are unchanged (NFKC → strip → lower-case → NFKC; `None` → `""`).
- **`exclude` — `clean_fields()` and `full_clean()` are not equivalent:**
  - `clean_fields(exclude=["email"])` leaves the email **untouched**: not normalized, not validated, exactly as
    Django skips an excluded field.
  - `full_clean(exclude=["email"])` skips only the field-level step for email. It still calls `clean()`, which
    **normalizes** the email and runs the model-level check (printable ASCII, error `email_not_ascii` reported
    under `__all__`). So an excluded email can still change and can still be rejected.
  - Without `exclude`, the email is also normalized when other fields fail (the blank-password error does not
    stop it).
- After the change `full_clean()` and `create_user()` accept and reject the same inputs and produce the same
  stored value (database-free tests: parity matrix, idempotency, `exclude`, empty, invalid syntax, non-ASCII, length boundaries).
- A non-ASCII *domain* (`user@bücher.de`) still passes Django's field validator (it converts the domain to
  Punycode for the check) and is then rejected by `User.clean()` with `email_not_ascii`.
- Unchanged: `save()` still does **not** validate email syntax (§3.2.2); `UserManager`, the database constraints
  and the migration are untouched. `validate_unique()` and `validate_constraints()` need the database; a
  PostgreSQL-gated test checks that `full_clean()` reports a padded, case-variant duplicate with the Django
  field-uniqueness code `unique` (it runs only in CI). That test does not exercise `UniqueConstraint(Lower("email"))`;
  the `test_db_` tests cover that constraint.

**P4 integration notes (not implemented now):**
- **Serializers** (DRF): the serializer's own `EmailField` validates *before* any model code runs, and the model
  override does not help there. A serializer must normalize with `normalize_email` **before** its field-level
  email validation (for example in `to_internal_value`/a pre-validation step) and should also call the
  model's validation rules where it relies on them. Serializer-level uniqueness checks must compare the
  normalized value.
- **Forms / admin** (`ModelForm`): the form field cleans before the model's `full_clean()` runs, so the model
  override does **not** solve form-level validation by itself. Django's `forms.EmailField` strips whitespace but
  does not lower-case or NFKC-fold, so fullwidth/compatibility input is rejected at the form field. Forms need
  equivalent early normalization (for example a normalizing form field via `formfield()`, or a `clean_email`
  that runs before validation).

### 3.3 Write paths that bypass `save()` — what protects integrity
| Path | Calls `save()`? | Python normalization / ASCII check | Database constraints (once migrated) |
|---|---|---|---|
| `Model.save()` / `create_user` | yes | applied | enforced |
| `bulk_create()` | no | **not applied** | enforced: duplicates, empty, upper-case, non-ASCII, space/control are rejected (`ignore_conflicts=True` would silently drop rows — avoid for users) |
| `QuerySet.update()` / `bulk_update()` | no | **not applied** | enforced |
| `loaddata` (`save_base(raw=True)`) | no | **not applied** | enforced (fixtures must use lower-case printable-ASCII emails) |
| Raw SQL | no | not applied | enforced |

Therefore: **application checks are a convenience; the database constraints are the guarantee** — as tested
in the disposable CI database (run 44167125574, PostgreSQL 17). The migration was also applied, without running these tests, to the disposable local Docker Compose database on 2026-11-18 (README); it has not been applied to any shared, Supabase or production database. `get_or_create(email="Ali@x.com")` does a case-sensitive lookup; callers must pass
a normalized email or use `email__iexact`.

## 4. `Membership` (specification only — code in P4)
```
User ──1───*── Membership ──*───1── Chain
                   └──*──0..1── Branch      (NULL = chain-wide role; set = branch role)
```
| Field | Definition |
|---|---|
| `user` | FK → `accounts.User`, `on_delete=CASCADE` |
| `chain` | FK → `tenancy.Chain`, `on_delete=PROTECT` |
| `branch` | FK → `tenancy.Branch`, null allowed; null required for `chain_admin`, `purchasing_manager` and `analyst`, set required for `branch_manager` and `pharmacist` |
| `role` | `chain_admin` / `purchasing_manager` / `branch_manager` / `pharmacist` / `analyst` (decided: Q2, ADR-0007; matrix: ADR-0014) |
| `is_active`, `created_at` | |

Constraints (planned):
1. Unique `(user, chain, branch, role)` with `nulls_distinct=False` (PostgreSQL 15+; local target is 17). One
   user may therefore hold several roles in the same branch, for example `branch_manager` and `pharmacist`.
2. `branch.chain_id == chain_id`: enforced by a composite FK `(chain_id, branch_id)` → `branch(chain_id, id)`
   (the branch table gets `UNIQUE(chain_id, id)`), not only in the service (ADR-0017 f).
3. Branch scope per role (ADR-0014): a database `CHECK` requires a non-null `branch` for
   `branch_manager`/`pharmacist` and a null `branch` for `chain_admin`/`purchasing_manager`/`analyst`
   (ADR-0017 f).
4. **MVP rule (Q3):** at most one *active* chain per user — service-level validation + test. A partial
   unique index cannot express it without a trigger, so it stays a service rule; it can be relaxed later
   without a schema change.
5. Nobody may create, change or deactivate their own memberships (ADR-0014), service-level + test.
6. The last active `chain_admin` of a chain cannot be deactivated or demoted (ADR-0014). The service locks
   the chain row with `SELECT ... FOR UPDATE` and re-counts active `chain_admin` memberships whose user is
   active; a concurrency test covers two simultaneous demotions (ADR-0017 f).
7. Re-adding a role that exists as an inactive membership reactivates that row; it never creates a
   duplicate (ADR-0014).

Authorization is evaluated per membership as a `(role, scope)` pair. An action on a branch is allowed
only if a single active membership grants it on that branch (or chain-wide, for chain-level roles);
permissions and scopes from different memberships are never combined (ADR-0014). Break-glass: the
platform admin may replace the `chain_admin` of a chain only when no active `chain_admin` membership
whose user is active exists; the command locks the chain row with `SELECT ... FOR UPDATE`, re-checks,
and audits with the platform admin as actor. Two concurrent break-glass commands cannot both succeed
(ADR-0014, ADR-0017 f).

Users are deactivated, never deleted, so the audit trail keeps its actor references. An erasure request
is served by anonymization: `email` and `full_name` are replaced with non-identifying values, the user
is deactivated, and the user id and audit rows remain; because audit rows hold no personal data, there
is nothing personal to erase there (ADR-0015). Audit rows are
append-only: no endpoint, admin action or management command updates or deletes them, and the
application database role has no `UPDATE` or `DELETE` privilege on the audit table (ADR-0014).

## 5. Tenant resolution (decided, P4; ADR-0016 d)
The tenant is derived **server-side** from the authenticated user's active `Membership`; never from request
input. Each request runs in one `transaction.atomic()` opened by the tenant middleware. Inside it, the
middleware sets `app.current_user` first, reads the active membership (the membership self-select policy
allows this before a chain is known), and only then sets `app.current_chain` with
`set_config(..., true)`. A user with no membership, an inactive membership, or more than one active chain
resolves to *no tenant* and receives **no** tenant data (deny by default, not "all"). A platform admin
(staff flag) never bypasses tenant resolution and gets no tenant data through the API; the audited platform
commands use `DATABASE_ADMIN_URL` for chain bootstrap. Cross-tenant tests cover: no membership, inactive
membership, branch belonging to another chain, guessed public codes (404), and a staff user without a
membership.

## 6. Tests
**DB-free (written, passing):** `USERNAME_FIELD`/`REQUIRED_FIELDS`; bigint PK; `AUTH_USER_MODEL`; the four
constraints are declared with the expected shape (the ASCII one uses `TRANSLATE`, not a regex) and no others
exist; normalization incl. NFKC, fullwidth, Kelvin sign and idempotence; ASCII accepted; fullwidth folded to
ASCII; Unicode local parts rejected; Unicode domains rejected with a Punycode hint; Punycode accepted verbatim;
empty/`None`; spaces and control characters; the Python validator accepts exactly the printable-ASCII code
points (checked for 0x01–0x2FF and selected others); `create_user`, `clean()` and `save()` reject identically
and `save()` never reaches the database layer; a characterization test documents that direct `save()` does
**not** validate email syntax (§3.2.2) while `create_user` and `clean_fields()` do; no tenant fields on `User`.

**DB-backed — skipped by default; EXECUTED AND PASSED in CI** (guard: `RUN_DB_CONSTRAINT_TESTS=1`, isolated
PostgreSQL only, see Q19; before CI run 44167125574 they had never been executed): server encoding is UTF8; the `TRANSLATE` expression agrees with the Python rule for
every probed code point; informational probe of the *rejected* regex alternative; bad values (empty, upper-case,
non-ASCII local part and domain, homoglyph, fullwidth, space, control, trailing newline, zero-width space) are
rejected by **`bulk_create`, `QuerySet.update()` and raw SQL**; every printable ASCII character except upper-case
letters is accepted (proves the generated literal, incl. quote, backslash, `%`); case-insensitive uniqueness and
case-insensitive lookup (an exact match on the normalized email since F13); Punycode domains stored verbatim and unique. The SQL of `accounts.0001_initial` was first rendered and
reviewed offline; it has since been applied and these tests executed in the disposable CI database. It has also been applied, without these tests, to the disposable local Docker Compose database (README, 2026-11-18). It must still be applied and tested on an isolated PostgreSQL of its own before it is applied to any shared, Supabase or production database.

**Wording rule:** the database constraints may be described as "verified on PostgreSQL 17 in disposable CI infrastructure (GitHub Actions run 44167125574)". They must not be described as verified on a local PostgreSQL, Docker, Supabase or production, nor on other PostgreSQL versions or locale/collation configurations.

## 7. Risks
- **Constraint ordering:** `0001_initial` now freezes this model's constraints; later changes need a new migration.
- **Supabase `rls_auto_enable` function** exists in the target project. Its behaviour on new `public` tables
  is unknown and must be understood (read-only) before any `migrate` against Supabase.
- **Django admin / `is_staff`**: decided in ADR-0016 f — admin is mounted only when `DEBUG`, `User` and
  `Group` are unregistered, only a read-only `Chain` is registered through the `admin` alias, and platform
  writes are audited commands. A staff flag never bypasses tenant resolution.
- Membership rules 2–3 now have database CHECKs and a composite FK (ADR-0017 f); the one-active-chain,
  self-membership and last-admin rules remain service-level and are tested, including the last-admin race.
- RFC 5321 treats the local part as case-sensitive; we deliberately do not (prevents duplicate accounts).
- **Syntactically malformed emails (e.g. `user@@example.com`) can be stored** through direct `save()` and every
  bypass path; syntax is validated only by `create_user` and `full_clean()` / serializers (§3.2.2).
- ASCII-only excludes legitimate internationalized addresses (accepted for the prototype; Q21, P9).
- Homograph domains in Punycode form are accepted (not detectable here).
- `loaddata` strictness (lower-case ASCII fixtures only).
- The `TRANSLATE` assumptions in §3.1.1 were verified only on PostgreSQL 17 in CI run 44167125574 (see the status note there); other versions and locale/collation configurations are unverified.

## 8. Not done / pending
`accounts.0001_initial` verified on PostgreSQL 17 in disposable CI only (run 44167125574); NOT applied to or verified on a local PostgreSQL, Docker, Supabase or production · no `Membership`/`Chain`/`Branch` code yet · other PostgreSQL versions and locale/collation configurations not tested · ADRs: ADR-0001 to ADR-0004, plus the P4 decisions in ADR-0016 (roles, tenant context, admin) and ADR-0017 (membership DB guards, public identifiers) (`docs/adr/`).
