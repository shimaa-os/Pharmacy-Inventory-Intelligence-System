# ADR-0002: Email is unique system-wide and case-insensitive, enforced in the database

## Status
Accepted - 2026-11-17, owner decision on Q18, recorded in `docs/design/ACCOUNTS_USER.md` section 1.

## Context
Email is the login identifier. `A@x.com` and `a@x.com` must not be two accounts, and uniqueness must hold
even for writes that bypass `Model.save()` (`bulk_create`, `QuerySet.update`, raw SQL, `loaddata`).

## Decision
Email is unique across the whole system (not per chain), compared case-insensitively. It is normalized in
one function (`normalize_email`) and guarded by database constraints declared on the model:
`UniqueConstraint(Lower("email"))`, a non-empty `CHECK`, and a lower-case `CHECK`. `unique=True` is also
kept because Django's system check `auth.E003` requires it for `USERNAME_FIELD`.

## Alternatives
- Unique per chain: conflicts with a global identity (ADR-0001) and complicates login.
- Application-level uniqueness only: bypassable, so not a guarantee.
- PostgreSQL `citext`: needs an extension; the functional constraint avoids it.

## Consequences
- **Verification status.** The constraints are declared in the model and in `accounts.0001_initial`. Their SQL was first reviewed offline. They were then **verified on PostgreSQL 17 in disposable CI infrastructure**: GitHub Actions run 44167125574 (commit 2368dee) applied the migration to a disposable `postgres:17` service container and all 16 database-backed tests passed (7 test functions; the bypass-write-path test passed all 10 cases; pytest 154 passed, 0 skipped; the CI checker printed `OK: every required PostgreSQL constraint test was executed.`).
- **Not verified:** a local PostgreSQL, Docker, Supabase or production database (the migration has not been applied to any of them), and other PostgreSQL versions or locale/collation configurations. Open question Q19 (isolated development/test databases) remains open for local work.
- Direct `User.save()` does not validate email syntax (known limitation, `ACCOUNTS_USER.md` section 3.2.2).
