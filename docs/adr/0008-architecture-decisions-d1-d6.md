# ADR-0008: Architecture decisions D1-D6

## Status
Accepted - 2026-11-19, owner answers in the P0 decision session (the recommended option was chosen for
each decision).

## Context
D1-D6 in `docs/OPEN_QUESTIONS.md` and `docs/ARCHITECTURE_PROPOSAL.md` section 11 were provisional and
unreviewed. P4 (database and multi-tenancy) and P5 depend on them.

## Decision
- **D1 - tenancy:** one shared schema; every tenant-owned row carries `chain_id`.
- **D2 - row-level security:** PostgreSQL RLS is added in **P4** as a second layer of tenant isolation.
- **D3 - browser authentication:** Django **session cookie** (httpOnly) with CSRF protection. A separate
  token scheme (JWT) is not used.
- **D4 - Supabase:** used as **managed PostgreSQL only**. Django owns users and roles; Supabase Auth is not
  used.
- **D5 - background processing:** **management commands / a scheduler first**; a worker is added only if
  needed.
- **D6 - stock storage:** store **snapshots with `as_of`** plus the transaction **ledger**.

## Alternatives
Schema per chain (D1), RLS in P8 or not at all (D2), JWT in a cookie (D3), Supabase Auth and RLS as the
primary mechanism (D4), a worker from the start (D5), ledger-only or snapshots-only storage (D6).

## Consequences
- D3 matches the interim policy added for audit F3 (`SessionAuthentication` only, browsable API only in
  development, public health endpoint without authentication).
- D4: the `SUPABASE_*` placeholders in `backend/.env.example` are not used by any code.
- D6 keeps the staleness information that the freshness rules (FR-05, FR-06) need.
- Q19 and Q20 (environment isolation, development credentials) remain open.
