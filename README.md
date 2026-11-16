# Pharmacy Inventory Intelligence System

Prototype (synthetic data only) for pharmacy chains: stock-out risk detection, coverage/replenishment
estimates, and pharmacist-reviewed medication alternatives. See `docs/` for the (provisional) design.

## Stack
Python 3.13 · Django 5.2 + Django REST Framework · PostgreSQL · (Next.js + TypeScript planned, P3)

## Layout
- `docs/` — discovery, architecture, database design, roadmap, open questions (all PROVISIONAL)
- `backend/` — Django project (`apps/` modules are empty skeletons; `domain/` is framework-free)

## Local development
```
cd backend
cp .env.example .env        # then edit; .env is git-ignored and must never be committed
uv sync
uv run pytest
```
Tests need a **dedicated local/test PostgreSQL**. Never point `DATABASE_URL` at a production database.

## Security notes
- **`pharmacy_dev` is strictly a local-development / throwaway-CI credential** (used in
  `docker-compose.yml` and `.github/workflows/ci.yml` for disposable Postgres containers).
  It must **never** be used in staging or production, and no real data may ever be placed behind it.
- `.env`, `.venv`, and credentials are git-ignored. Supabase secret keys bypass RLS: server-side only,
  never in frontend code or committed files.
- No migrations have been run. Do not run `migrate` against any shared database without explicit approval.
