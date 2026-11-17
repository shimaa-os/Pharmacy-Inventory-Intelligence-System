# ADR-0004: Custom `User` model before the first migration, with a `bigint` id

## Status
Accepted - 2026-11-17, owner approvals recorded in `docs/design/ACCOUNTS_USER.md` sections 1-2.

## Context
Django requires `AUTH_USER_MODEL` to be set before the first `migrate` of any app; changing it afterwards
is very costly.

## Decision
Define `accounts.User` (`AbstractBaseUser` + `PermissionsMixin`, `email` as `USERNAME_FIELD`) and set
`AUTH_USER_MODEL = "accounts.User"` before any migration exists. The primary key is `BigAutoField`
(`bigint`), as approved by the owner.

## Alternatives
- Django's default `auth.User`: username login, hard to replace later.
- UUID primary key: not chosen by the owner.

## Consequences
- `accounts.0001_initial` (contains the `User` model) has been generated. Its SQL was first rendered and reviewed offline; it was then applied and tested on **PostgreSQL 17 in disposable CI infrastructure only** (GitHub Actions run 44167125574 (commit 2368dee), a disposable `postgres:17` service container; all 16 PostgreSQL constraint tests passed).
- It has **not** been applied to or verified on a local PostgreSQL, Docker, Supabase or production database.
- `is_staff` only grants Django admin access, not tenant data access.
