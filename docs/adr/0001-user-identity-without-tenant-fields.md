# ADR-0001: `User` is a global identity with no tenant fields

## Status
Accepted - 2026-11-17, owner decision on Q17 (option c), recorded in `docs/design/ACCOUNTS_USER.md` section 1.

## Context
Chain-scoped data needs a way to tie a user to a chain/branch. `accounts.User` could carry a `chain`
foreign key (nullable or not) or stay tenant-free and be linked through a separate table.

## Decision
`accounts.User` has **no** `chain`, `branch`, `role` or other tenant column. A user's link to a chain or
branch exists only through a separate `Membership` model, implemented in P4. A test guards the absence of
tenant fields on `User`.

## Alternatives
- Non-null `chain` FK on `User`: forbids platform-level users and multi-chain users.
- Nullable `chain` FK on `User`: the null would mean "platform user", mixing two concepts in one column.
- Defer the decision: risks a costly change after the first migration.

## Consequences
- Identity is independent of tenancy.
- Tenant resolution requires `Membership` (P4). Until then no user has any tenant access.
- The `Membership` details (single vs. multiple chains, Q3; role list, Q2; tenant-resolution rule) are
  **not** decided here and remain PROVISIONAL.
