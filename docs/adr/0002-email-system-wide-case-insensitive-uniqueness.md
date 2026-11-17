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
- **The constraints are declared and their SQL was reviewed offline only.** `accounts.0001_initial` has been generated but
  NOT applied or executed on PostgreSQL (its SQL was rendered and reviewed offline only), and the 16
  database-backed tests have never been executed (they need an isolated PostgreSQL,
  open question Q19). The database guarantee is therefore not yet verified.
- Direct `User.save()` does not validate email syntax (known limitation, `ACCOUNTS_USER.md` section 3.2.2).
