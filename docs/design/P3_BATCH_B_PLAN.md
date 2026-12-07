# P3 batch B plan - frontend skeleton and login

**Status:** proposal for the owner's sign-off, 2026-12-07. This document decides the two questions
that `docs/adr/0013-p3-freshness-policy-and-data-source.md` left open (H11 and the development
user). Nothing here is approved until the owner says so; ADR-0013 is updated only when the
decisions are accepted.

## 1. Scope

From the P3 plan, section 8, row B:

| Item | Detail |
|---|---|
| `frontend/` | Next.js + TypeScript, App Router, npm with a committed `package-lock.json`; exact versions pinned and verified when the batch starts (P3 plan, 7a) |
| Type generation | OpenAPI -> TypeScript types, generated from the live schema and committed, with a drift check |
| Strings | One English strings module (P3 plan, 7a; Q10) |
| Auth UI | Login page, logout, session display |
| Backend auth | `POST /api/v1/auth/login/`, `POST /api/v1/auth/logout/`, `GET /api/v1/auth/me/`, plus a way to obtain the CSRF cookie |
| Development user | `create_dev_user` management command; refuses to run when `DEBUG` is false |
| Database | **needs PostgreSQL and `migrate` of the existing migrations only** (G6): the owner's explicit approval is requested before it runs |

## 2. Decisions proposed (owner sign-off needed)

### D1. H11 - the query-parameter policy of the authentication endpoints

**Recommended:** the four auth endpoints allow **no query parameters at all**. Every query
parameter, including `format`, is rejected with HTTP 400 in the existing error format, using the
same allow-list mixin as the read-only endpoints.

Evidence: `QueryParameterAllowListMixin` already exists and is tested. It moves from
`apps/inventory/api/params.py` to `config/api_params.py` so that `apps.accounts` does not have to
import from `apps.inventory`; the inventory module re-exports the name, so every existing import
and test keeps working.

| Option | Trade-off |
|---|---|
| **No parameters (recommended)** | Consistent with H8/H10, no new surface, nothing to document twice. `?next=` is rejected; the SPA routes itself after login, so nothing is lost |
| Allow only `next` | Convenience for server-rendered redirects, but `next` is an open-redirect surface and this API has no server-rendered pages |
| Exempt the auth endpoints from the check | Inconsistent: two policies in one API, and `?format=` would silently change behaviour |

### D2. The password environment variable

**Recommended:** `DEV_USER_EMAIL` (login identifier, default `dev@example.com`) and
`DEV_USER_PASSWORD` (**no default**: the command refuses to run without it). The command never
prints the password and never writes it to a file.

| Option | Trade-off |
|---|---|
| **`DEV_USER_PASSWORD` (recommended)** | Short, obvious, matches the other domain-prefixed names (`INVENTORY_*`, `FRESHNESS_*`, `DB_*`) |
| `DJANGO_DEV_USER_PASSWORD` | Groups auth settings visually, but the `DJANGO_` prefix in this project means "Django project setting", not "Django app domain" |
| A fixed password in a fixture | Rejected: a known password in the repository is worse than an environment variable |

Password length: the command runs Django's configured validators, so `MinimumLengthValidator`
and `CommonPasswordValidator` apply. It refuses a password that fails them.

### D3. Linking the development user to one fixture chain

**Recommended:** `DEV_USER_CHAIN_ID`, validated at start-up against the configured inventory chain.
When the inventory API is enabled and the two disagree, start-up fails with
`ImproperlyConfigured` rather than serving another chain's rows.

| Option | Trade-off |
|---|---|
| **Environment variable (recommended)** | No migration, no model change, works before P4 builds real tenancy. Untracked in the database, so it must be revisited in P4 |
| A field on `accounts.User` | Honest data model, but it is tenancy, and tenancy is P4; it would also need a migration now |
| Hard-coded `chain-01` in the code | Simplest, but a fixture detail leaks into production code |

### D4. Cross-origin handling between Next.js and Django

**Recommended:** a **same-origin proxy**. `frontend/next.config.ts` rewrites `/api/:path*` to
`http://127.0.0.1:8000/api/:path*`. No CORS dependency is added.

| Option | Trade-off |
|---|---|
| **Same-origin proxy (recommended)** | Session cookie and CSRF work with no CORS at all, no new dependency, and dev matches production (one origin). Cost: one extra hop in development |
| `django-cors-headers` with one explicit origin and credentials | Works, but adds a dependency (G4 approval), a second origin to configure, and a class of misconfiguration (`*` with credentials is invalid) that the proxy simply cannot have |

Consequence to test explicitly: with the proxy, Django sees the original `Host` header. If the
`Origin` of a `POST` does not match, the CSRF check fails; the acceptance test asserts a
successful login **through the proxy**, not only against port 8000.

### D5. How the frontend obtains the CSRF cookie

**Recommended:** `GET /api/v1/auth/csrf/` - `AllowAny`, sets the `csrftoken` cookie and returns
`{"csrfToken": "<token>"}`.

Why a dedicated endpoint: login must itself be CSRF-protected, so the browser needs a token
before it is authenticated. `me` cannot provide it (it requires a session), and relying on the
admin page to set the cookie is not a contract.

| Option | Trade-off |
|---|---|
| **Dedicated endpoint (recommended)** | Explicit, testable, works for an anonymous browser |
| `ensure_csrf_cookie` on the login page response | Fewer endpoints, but the frontend must call a page it does not otherwise need, and the contract is implicit |
| Exempt login from CSRF | Rejected: login CSRF lets an attacker sign the victim into the attacker's account |

### D6. Status codes for a failed login

**Recommended:** wrong credentials -> **401** with the existing code `authentication_failed`
(message already fixed in `config/api_errors.py`); missing or malformed fields -> **400**
`validation_error`; an unauthenticated call to `me` -> **403** `not_authenticated`, which is the
behaviour batch A already documents for DRF's session-only setup.

Trade-off: some HTTP clients treat any 401 as "session expired" and redirect to the login page.
The frontend must distinguish "wrong password" from "not signed in" by the endpoint it called,
not by the status alone. Reusing the existing code avoids inventing a parallel vocabulary.

## 3. HTTP contract

| Endpoint | Auth | CSRF | Query params | Success | Errors |
|---|---|---|---|---|---|
| `GET /api/v1/auth/csrf/` | none | not required | none | 200 `{"csrfToken": "..."}` and the cookie | 400 unsupported parameter |
| `POST /api/v1/auth/login/` | none | **required** | none | 200 `{"id", "email"}`, session cookie set | 400 validation, 401 `authentication_failed`, 403 `csrf_failed`, 400 unsupported parameter |
| `POST /api/v1/auth/logout/` | required | **required** | none | 204, session cleared | 403 `not_authenticated`, 403 `csrf_failed`, 400 unsupported parameter |
| `GET /api/v1/auth/me/` | required | not required | none | 200 `{"id", "email"}` | 403 `not_authenticated`, 400 unsupported parameter |

`me` returns only the requester's own `id` and `email`: no password hash, no groups, no chain. The
chain stays server-side; the read-only endpoints already scope by it.

## 4. Backend files

| File | Change |
|---|---|
| `config/api_params.py` | **new**: `QueryParameterAllowListMixin`, `SERVER_CONTROLLED_PARAMETERS`, moved from the inventory module |
| `apps/inventory/api/params.py` | re-exports the moved names; `SEARCH_MAX_LENGTH` stays here |
| `apps/accounts/api/__init__.py` | new package |
| `apps/accounts/api/serializers.py` | `LoginSerializer` (email + password), `MeSerializer` (id + email) |
| `apps/accounts/api/views.py` | `CsrfView`, `LoginView`, `LogoutView`, `MeView`; login and logout wrapped in `csrf_protect` |
| `apps/accounts/api/urls.py` | the four routes |
| `config/urls.py` | `api/v1/auth/` included unconditionally (auth is not inventory-gated) |
| `apps/accounts/management/commands/create_dev_user.py` | new command: refuses when `DEBUG` is false, reads `DEV_USER_EMAIL` / `DEV_USER_PASSWORD`, creates or updates the user |
| `apps/accounts/apps.py` | validates `DEV_USER_CHAIN_ID` against the inventory chain at start-up |
| `backend/.env.example` | documents `DEV_USER_EMAIL`, `DEV_USER_PASSWORD`, `DEV_USER_CHAIN_ID` |

## 5. Frontend files

| File | Change |
|---|---|
| `frontend/package.json`, `package-lock.json` | pinned versions; scripts: `dev`, `build`, `test`, `gen:types`, `check:types` |
| `frontend/next.config.ts` | the same-origin proxy rewrite (D4) |
| `frontend/src/lib/strings.ts` | every user-visible string, in one module (Q10) |
| `frontend/src/lib/api.ts` | one fetch wrapper: `credentials: "include"`, parses `{detail, code}`, never logs the password |
| `frontend/src/lib/auth.ts` | `getCsrf`, `login`, `logout`, `me` |
| `frontend/src/app/login/page.tsx` | the form: idle, pending, wrong password, validation error, network error |
| `frontend/src/app/page.tsx` | placeholder protected page: shows the signed-in email, a logout button, and the "decision support, not clinical advice" disclaimer footer is batch C |
| `frontend/src/api/schema.d.ts` | generated types, committed; drift checked in CI |
| `frontend/scripts/check-api-types.mjs` | regenerates into a temporary file and fails when it differs from the committed one |

## 6. Tests required in batch B

Backend (these need a live database, unlike batch A):

1. `csrf`: anonymous, sets the cookie, returns a token, rejects any query parameter.
2. `login`: correct credentials -> 200 and a session cookie; wrong password -> 401
   `authentication_failed`; missing field -> 400 `validation_error`; no CSRF token -> 403
   `csrf_failed`; any query parameter -> 400; the response never contains the password or its hash.
3. `logout`: -> 204 and the session is really gone (a following `me` is 403); anonymous -> 403;
   no CSRF -> 403.
4. `me`: -> 200 with only `id` and `email`; anonymous -> 403 `not_authenticated`; a second user's
   credentials never return the first user's data.
5. `create_dev_user`: refuses when `DEBUG` is false; refuses without `DEV_USER_PASSWORD`; refuses a
   password that fails the validators; creates the user with a hashed password; is safe to run
   twice; prints the email but never the password.
6. `DEV_USER_CHAIN_ID`: a mismatch with the inventory chain stops start-up; a match passes.
7. The moved allow-list: every existing inventory query-parameter test still passes unchanged.
8. Login **through the Next.js proxy** is covered by the batch D Playwright smoke test; batch B
   asserts the proxy configuration exists and points at the API base URL.

Frontend:

9. The strings module has no hard-coded user-visible text elsewhere (a lint-style test over `src/`).
10. The login form renders the four states from a mocked API client.

**Local consequence, stated honestly:** these tests are `django_db`, so without a running
PostgreSQL they error exactly like `tests/test_health.py` does today (now in ~4 s, thanks to the
connect timeout). Batch B therefore needs the Compose database for a green local run; CI provides
one. This is the cost of G6 and the reason it is a gate.

## 7. Gates

1. Owner sign-off on D1-D6 (this document).
2. G6: explicit approval to start PostgreSQL (`docker compose up -d db`) and run `migrate`.
3. G4: approval for the npm dependencies of `frontend/` and for `openapi-typescript`.
4. The usual per-PR gates: implement, independent read-only review, commit, push and PR, CI, merge.

## 8. Out of scope

Registration, password reset, roles and permissions beyond `IsAuthenticated`, tenancy and RLS
(P4), the branch and product views (batch C), Playwright and the Compose `web` service (batch D),
any change to the batch A data contract.

## 9. Estimate

5 working days: backend auth and its tests 1.5, frontend skeleton and login 2, tooling and type
drift check 0.5, review and CI 1.
