# ADR-0006: Fixed technology stack

## Status
Accepted - 2026-11-17, owner confirmation in P1 Step 5 (the stack was given by the owner at the start, with no comparison requested).

## Context
The owner specified the stack and asked for no comparison with alternatives.

## Decision
- Backend: Python + Django + Django REST Framework.
- Database: PostgreSQL.
- Frontend (later phases): Next.js + TypeScript.

## Alternatives
Other backends (for example FastAPI) were intentionally not evaluated, on the owner's instruction.

## Consequences
- The choice does **not** settle the open decisions built on top of it (D1-D6, hosting, Supabase usage).
  Supabase as managed PostgreSQL (D4) remained PROVISIONAL when this ADR was written; it was accepted on 2026-11-19 (ADR-0008).
- Pinned versions live in `backend/pyproject.toml` and `backend/uv.lock`, not in this ADR.
