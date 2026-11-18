# Pharmacy Inventory Intelligence System

Prototype (synthetic data only) for pharmacy chains: stock-out risk detection, coverage/replenishment
estimates, and pharmacist-reviewed medication alternatives. See `docs/` for the (provisional) design.

## Stack
Python 3.14 · Django 5.2 + Django REST Framework · PostgreSQL · (Next.js + TypeScript planned, P3)

## Layout
- `docs/` — discovery, architecture, database design, roadmap, open questions (all PROVISIONAL)
- `backend/` — Django project (`apps/` modules are empty skeletons; `domain/` is framework-free)

## Local development
The authoritative Python version is **3.14**, declared in `backend/.python-version` and used by CI (`setup-uv`) and the Dockerfile. `pyproject.toml` keeps the minimum `requires-python = ">=3.13"`.
```
cd backend
cp .env.example .env        # then edit; .env is git-ignored and must never be committed
uv sync
uv run pytest
```
Tests need a **dedicated local/test PostgreSQL**. Never point `DATABASE_URL` at a production database.

### Docker (local development only, not yet verified end to end)
`docker compose up --build` starts a disposable PostgreSQL and the API (Django `runserver`, DEBUG on) on
`127.0.0.1` only. The stack does **not** run migrations: until `migrate` is run, the database is empty and
the app endpoints fail even though `/api/v1/health/` answers (it only checks that the database is
reachable). Run migrations as an explicit, deliberate step against this disposable compose database only
(`docker compose run --rm api uv run --frozen --no-dev python manage.py migrate`; the dependencies live in the image's `/app/.venv`, so a bare `python` would not find Django), never automatically and never against a shared database.

## Security notes
- **`pharmacy_dev` is strictly a local-development / throwaway-CI credential** (used in
  `docker-compose.yml` and `.github/workflows/ci.yml` for disposable Postgres containers).
  It must **never** be used in staging or production, and no real data may ever be placed behind it.
- **Compose publishes its ports on `127.0.0.1` only** (PostgreSQL 5432, API 8000), so the dev database and
  the DEBUG API are not published on LAN/Wi-Fi interfaces. This does not isolate them from local
  processes and users on the host or from other containers on the compose network, and a local
  `docker-compose.override.yml` could add more published ports. Keep the binding as it is.
- `.env`, `.venv`, and credentials are git-ignored. Supabase secret keys bypass RLS: server-side only,
  never in frontend code or committed files.
- No migration has been applied to any local, shared, Supabase or production database. (CI applies `accounts.0001_initial` to a disposable PostgreSQL service on every run; run 44167125574 passed.) Do not run `migrate` against any shared database without explicit approval.
