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

### Which tests need PostgreSQL
- Most tests are database-free and run anywhere.
- `tests/test_health.py::test_health_ok_and_public` needs a reachable PostgreSQL (it calls `/api/v1/health/`).
- The `test_db_*` tests in `tests/test_accounts_user.py` check the database-level email rules (constraints,
  unique index) on a real PostgreSQL. They are **skipped unless `RUN_DB_CONSTRAINT_TESTS=1`**, so a plain run
  never touches a database by accident. Set the variable only when `DATABASE_URL` points to a disposable
  database: pytest-django creates and drops a `test_` database next to it.
- CI sets the variable against a throwaway PostgreSQL service, then runs
  `.github/scripts/check_db_tests_executed.py` on the JUnit report. That script fails the job if a required
  `test_db_*` test is missing, skipped or failed, so a skipped database test cannot make CI pass silently.

### Docker (local development only)
`docker compose up --build` starts a disposable PostgreSQL and the API (Django `runserver`, DEBUG on) on
`127.0.0.1` only. The stack does **not** run migrations: until `migrate` is run, the database is empty and
the app endpoints fail even though `/api/v1/health/` answers (it only checks that the database is
reachable). Run migrations as an explicit, deliberate step against this disposable compose database only
(`docker compose run --rm api uv run --frozen --no-dev python manage.py migrate`; the dependencies live in the image's `/app/.venv`, so a bare `python` would not find Django), never automatically and never against a shared database.

`docker compose down` stops the stack and keeps the data; `docker compose down -v` also deletes the data volume.

**Verification status (2026-11-18, one machine: Docker Desktop with WSL2 on Windows).** The image builds and
runs as a non-root user; the database healthcheck turns healthy; the migrations apply to the compose database;
`/api/v1/health/` returns 200; the data survives `docker compose down` (without `-v`); both ports answer on
`127.0.0.1` and not on the machine's other addresses (tested from the same machine, not from another device).
CI does not build the image or use compose, so none of this is re-checked automatically.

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
- Migrations have only been applied to disposable databases: the CI PostgreSQL service (on every run) and, on 2026-11-18, the local compose database. None has been applied to any shared, Supabase or production database. Do not run `migrate` against any shared database without explicit approval.
