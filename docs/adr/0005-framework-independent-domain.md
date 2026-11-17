# ADR-0005: The domain package is independent of frameworks and infrastructure

## Status
Accepted - 2026-11-17, owner approval in chat during P1 Step 5 (the requirement was first stated in the Step 1 review).

## Context
Stock-coverage, freshness and matching rules will change as the business rules are decided. They must be
testable without a database or HTTP stack and must not be coupled to an ORM.

## Decision
`backend/domain/` contains plain Python types and, in later phases, pure functions. It imports **only the
Python standard library** (and other `domain` modules). It must not import Django, DRF, psycopg,
django-environ, `apps.*`, `config`, or any HTTP/DB client. This is enforced by an AST allowlist test
(`backend/tests/domain/test_independence.py`) that accepts only standard-library and `domain` imports,
allows relative imports only within the package (`from . import x`; `from .. import x` is rejected), and
explicitly blocks standard-library modules for network, database, process and dynamic-import access
(for example `socket`, `http`, `urllib`, `sqlite3`, `subprocess`, `importlib`, `builtins`, `runpy`,
`pickle`, `multiprocessing`) plus calls to `__import__`, `exec` and `eval`. The check enforces
**framework independence**: it blocks framework, network and database imports. It does **not** prevent
all standard-library I/O (`os`, `pathlib` and `open()` are not blocked), and the domain is **not**
described as sandboxed; a fresh-interpreter import test is a backstop, not a proof. The domain uses simple frozen dataclasses and enums; no ABC or
`Protocol`, no base classes. Products are identified by opaque string ids, never database ids. Business rules
(thresholds, windows, matching criteria) have no default values in the domain.

## Alternatives
- Business logic inside Django models/services: faster at first, but couples rules to the ORM and the DB.
- A denylist of frameworks: misses unknown imports; an allowlist fails closed.
- Allow pandas/NumPy in the domain: rejected for now (it would change `pyproject.toml` and `uv.lock`); can be
  revisited with explicit owner approval and an explicit change to the allowlist.

## Consequences
- Adapters in `apps/` convert ORM rows to domain types and back.
- A third-party library in the domain needs a deliberate decision and a test change.
