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
- No migration has been generated or applied yet; the first one will contain the `User` model.
- `is_staff` only grants Django admin access, not tenant data access.
