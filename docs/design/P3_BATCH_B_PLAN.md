# P3 batch B plan - frontend skeleton and login

**Status:** D1-D6 **approved by the owner on 2026-12-07**, with the additions recorded below.
D7 is **pending approval**; D8 is a **recommendation, not approved**. ADR-0013 records the same
status. Nothing in this document is implemented beyond what the sections below say.

## 1. Scope

From the P3 plan, section 8, row B:

| Item | Detail |
|---|---|
| `frontend/` | Next.js + TypeScript, App Router, npm with a committed `package-lock.json`; exact versions pinned and verified when the batch starts (P3 plan, 7a) |
| Type generation | OpenAPI -> TypeScript types, generated from the live schema and committed, with a drift check |
| Strings | One English strings module (P3 plan, 7a; Q10) |
| Auth UI | Login page, logout, session display |
| Backend auth | `POST /api/v1/auth/login/`, `POST /api/v1/auth/logout/`, `GET /api/v1/auth/me/`, and `GET /api/v1/auth/csrf/` |
| Development user | `create_dev_user` management command; refuses to run when `DEBUG` is false |
| Database | **needs PostgreSQL and `migrate` of the existing migrations only** (G6): approved and running (2026-12-07) |

## 2. Decisions

**Status legend:** **Approved** = the owner decided it; **Pending** = proposed, waiting for the
owner; **Recommendation** = analysed, not approved, must not be implemented.

### D1. H11 - the query-parameter policy of the authentication endpoints - **Approved**

Approved as recommended on 2026-12-07. The four auth endpoints allow **no query parameters at all**.
Every query parameter, including `format`, is rejected with HTTP 400 in the existing error format,
using the same allow-list as the read-only endpoints.

The allow-list mixin **and the three query-parameter error constructors** move from
`apps/inventory/` to `config/api_params.py`, so `apps.accounts` does not import from another app;
the inventory modules re-export the names, so existing imports and tests are unchanged.

| Option | Trade-off |
|---|---|
| **No parameters (approved)** | Consistent with H8/H10, no new surface. `?next=` is rejected; the SPA routes itself after login, so nothing is lost |
| Allow only `next` | Convenient for server-rendered redirects, but `next` is an open-redirect surface and this API has no server-rendered pages |
| Exempt the auth endpoints | Inconsistent: two policies in one API, and `?format=` would silently change behaviour |

### D2. The password environment variable - **Approved, with additions**

- `DEV_USER_EMAIL` is the login identifier, default `dev@example.com`.
- `DEV_USER_PASSWORD` has **no default**. The command refuses to run without it, never prints it,
  never writes it to a file and never echoes it in an error.
- `create_dev_user` **refuses to run when Django settings indicate production** (`DEBUG` is false).
- `backend/.env.example` documents `DEV_USER_PASSWORD=` **with an empty value**: never an actual
  password and never a default.
- The password must pass Django's configured validators (`MinimumLengthValidator`,
  `CommonPasswordValidator`, `NumericPasswordValidator`).

| Option | Trade-off |
|---|---|
| **`DEV_USER_PASSWORD` (approved)** | Short, obvious, matches the other domain-prefixed names (`INVENTORY_*`, `FRESHNESS_*`, `DB_*`) |
| `DJANGO_DEV_USER_PASSWORD` | Groups auth settings visually, but `DJANGO_` in this project means "Django project setting" |
| A fixed password in a fixture | Rejected: a known password in the repository is worse than an environment variable |

### D3. Linking the development user to one fixture chain - **Approved**

`DEV_USER_CHAIN_ID`, validated **at start-up** against the configured inventory chain. When the
inventory API is enabled and the two disagree, start-up fails with `ImproperlyConfigured` rather
than serving another chain's rows. The validation is **fail-closed and stays that way**: no
fallback, no warning-only mode and no silent default.

| Option | Trade-off |
|---|---|
| **Environment variable (approved)** | No migration, no model change, works before P4 builds real tenancy. Not stored in the database, so P4 must replace it |
| A field on `accounts.User` | Honest data model, but that is tenancy, and tenancy is P4; it would need a migration now |
| Hard-coded `chain-01` | A fixture detail would leak into production code |

### D4. Cross-origin handling, cookies and HTTPS - **Approved, with additions**

A **same-origin setup**: the browser talks only to the Next.js origin, and the Next.js server
proxies `/api/*` to Django. **Production uses the same same-origin shape** (a reverse proxy or the
Next.js server in front of Django); no CORS dependency is added.

Approved cookie settings:

| Cookie | `HttpOnly` | `SameSite` | `Secure` |
|---|---|---|---|
| Session (`sessionid`) | **True** | **Lax** | **True** in production |
| CSRF (`csrftoken`) | **True** | **Lax** | **True** in production |

`Secure=True` is set from `not DEBUG`, because a `Secure` cookie is never sent over plain HTTP and
local development is `http://localhost`. A test asserts that `DEBUG=False` implies `Secure=True`
for both cookies, so production cannot silently lose it. **HTTPS is a deployment requirement**:
TLS terminates at the proxy in front of Django, and `SECURE_PROXY_SSL_HEADER` is configured when
that proxy is added. This is a gate for batch D, not a batch B code change.

Consequence to test explicitly: through the proxy, Django sees the original `Host` header. If a
`POST`'s `Origin` does not match, the CSRF check fails. The acceptance test logs in **through the
proxy**, not only against port 8000.

#### D4.1 How the frontend sends the CSRF token when the CSRF cookie is `HttpOnly`

The approved settings create a real constraint, so it is stated plainly:

- Django's CSRF check is a **double submit**: the request must carry the token in
  `X-CSRFToken`, *and* it must match the token in the `csrftoken` cookie (or the session).
- JavaScript cannot read an `HttpOnly` cookie, and D5 forbids the endpoint from returning the
  token in its body. So the browser cannot put the token in a header by itself.
- Therefore **the token is attached server-side, by our own same-origin proxy**:
  1. `GET /api/v1/auth/csrf/` sets the `HttpOnly` `csrftoken` cookie (D5). The browser now holds
     the token but cannot read it.
  2. The browser sends every API request to the Next.js origin; the `HttpOnly` cookie is attached
     automatically because it is same-origin.
  3. Next.js middleware (`frontend/src/middleware.ts`) reads the `csrftoken` cookie **on the
     server** and sets `X-CSRFToken` on the request it forwards to Django.
  4. Django performs its normal check: header token vs cookie token, plus the `Origin`/`Host`
     check on unsafe methods.

**Security implications, stated honestly:**

- What still protects the request: `SameSite=Lax` means a cross-site `POST` does **not** carry the
  cookie, so the proxy has no token to forward and Django rejects the request. Django's own
  `Origin` check adds a second, independent guard.
- What the token adds: defence in depth against attacks that manage to attach cookies to a
  cross-origin request (for example a mis-scoped cookie on a shared parent domain). The comparison
  is still real; it is simply performed by our proxy rather than by browser JavaScript.
- What this does **not** buy: the token was never a secret from the browser, and this design does
  not make it one. Django's own documentation rates `CSRF_COOKIE_HTTPONLY` as low benefit; the
  approved setting is a defence-in-depth preference, not a fix for a vulnerability. The honest
  cost is that the "send the token" step now depends on our proxy being correct, which is why the
  proxy is tested (section 6).
- Token rotation: Django rotates the CSRF token at login. Because the proxy re-reads the cookie on
  every request, the frontend never caches a token and rotation needs no client code.

| Option | Trade-off |
|---|---|
| **Proxy injects `X-CSRFToken` (approved)** | Keeps `HttpOnly`; no CORS; one place to test. Cost: the proxy is now security-relevant |
| `CSRF_COOKIE_HTTPONLY=False` and read the cookie in JS | Django's common pattern and one line of code, but the owner explicitly forbade weakening the flag |
| `CSRF_USE_SESSIONS=True` | Token never touches a cookie, but there is then no CSRF cookie to set, which contradicts D5 |
| Deliver the token in the endpoint body | Defeats the purpose of `HttpOnly` and contradicts D5 |

### D5. Obtaining the CSRF cookie - **Approved, with additions**

`GET /api/v1/auth/csrf/` is **GET-only** and returns **no response data**: `204 No Content`, with
the `csrftoken` cookie set and nothing else. Its only purpose is to set the cookie. Any other
method returns `405 method_not_allowed`; any query parameter returns `400`.

It is `AllowAny`: it must work before the user is authenticated, otherwise login could not be
CSRF-protected. It never returns the token itself.

| Option | Trade-off |
|---|---|
| **GET-only, 204, cookie only (approved)** | Minimal surface, nothing for JavaScript to read, testable |
| Returning `{"csrfToken": ...}` | Convenient, but hands the token to JavaScript and contradicts the `HttpOnly` requirement |
| `ensure_csrf_cookie` on a page | Implicit contract; the SPA would depend on a page it does not need |
| Exempt login from CSRF | Rejected: login CSRF lets an attacker sign the victim into the attacker's account |

### D6. Failed-login responses - **Approved, with additions**

Wrong credentials -> **401** with the existing code `authentication_failed`; missing or malformed
fields -> **400** `validation_error`; an unauthenticated `me` -> **403** `not_authenticated`
(batch A's documented behaviour for DRF's session-only setup).

**Unknown email and wrong password must be indistinguishable**: same status, same code, same
message, and **comparable response timing**. For an unknown address the code must perform a dummy
password hash so the response does not return measurably faster.

Evidence that Django already does this: `ModelBackend.authenticate` calls
`UserModel().set_password(password)` when the user does not exist, which runs the password hasher
once and discards the result. The implementation relies on that documented behaviour, adds a test
that asserts both cases produce an identical status and body, and does not add a second dummy hash
of its own.

Trade-off: 401 can read as "session expired" to some clients. The frontend distinguishes "wrong
password" from "not signed in" by the endpoint it called, not by the status alone.

### D7. Login brute-force protection - **PENDING THE OWNER'S APPROVAL (do not implement)**

| # | Question | Options | Recommendation | Trade-off | Hard to change later | Security-sensitive? |
|---|---|---|---|---|---|---|
| **D7** | How are repeated failed logins slowed down? | (a) DRF built-in throttling, scoped to login, cache-backed, keyed by IP **and** by account; (b) `django-axes` (account + IP lockout, DB-backed); (c) `django-ratelimit` (decorator, cache); (d) edge/WAF rate limiting only | **(a)** two scopes on the login endpoint: a generous per-IP limit and a tighter per-account limit, with **exponential backoff instead of a hard lockout**, reusing the existing `429 throttled` code | No new dependency and no new storage in development, but a **shared cache (Redis) is required once more than one Django process runs**; thresholds need tuning; per-account limits can be abused to lock a known user out, so backoff rather than lockout | Medium: thresholds and the 429 contract are user-visible, but the storage backend can change later without touching clients | **Yes** |

Analysis the owner should weigh:

- **Account-based** protects one account from being guessed, but a hard lockout is itself a
  denial-of-service tool against a known pharmacist's address. Use increasing delay, not "locked".
- **IP-based** blocks spraying across many accounts, but pharmacies commonly sit behind one NAT
  address, so per-IP limits must be generous (a whole shop shares one address).
- **Distributed deployment:** DRF throttles use Django's cache. `LocMemCache` is per-process, so
  the limits would not hold across workers. A shared cache (Redis) or a DB-backed store is
  required then; today's single-process development setup does not need it.
- **Denial of service:** unbounded counters are a memory/storage risk; the cache must have a TTL.
  Trusting `X-Forwarded-For` from an untrusted client lets an attacker bypass per-IP limits, so
  the client IP comes from `REMOTE_ADDR` until a trusted proxy is configured.

### D8. Session lifetime and logout invalidation - **RECOMMENDATION, NOT APPROVED**

Nothing in this section is implemented yet; the current code keeps Django's defaults.

| Item | Recommendation | Reasoning |
|---|---|---|
| **Idle timeout** | **30 minutes** | A pharmacy counter can be left unattended mid-transaction; 30 minutes is the common clinical default. Needs `SESSION_COOKIE_AGE=1800` **and** `SESSION_SAVE_EVERY_REQUEST=True`, because Django's age otherwise resets only when the session is modified |
| **Absolute maximum** | **8 hours** (one shift) | An idle timeout alone can be kept alive forever by a script; a stored `login_at` timestamp checked on each request bounds it. 8 hours matches a shift and avoids a mid-shift logout |
| **Expiration behaviour** | API returns `403 not_authenticated`; the UI shows the login page with "your session expired" | No silent background refresh: a refresh would defeat the timeout. An explicit message avoids the user believing their work was saved |
| **Logout invalidation** | **Server-side**: `django.contrib.auth.logout()` flushes the session row, so the cookie is dead immediately | Deleting the cookie client-side alone would leave a valid server session that an attacker holding the cookie could replay |
| **Session cookie** | Session cookie (no `Max-Age`), so closing the browser ends it, with the 8-hour cap as backstop; `HttpOnly`, `SameSite=Lax`, `Secure` in production (D4) | Trade-off: users must log in again after closing the browser. Safer on a shared shop terminal |
| **Rotation after authentication** | **Yes** - Django's `login()` cycles the session key and rotates the CSRF token | Prevents session fixation; already built in, no custom code |
| **Storage** | Django's default DB-backed sessions | Enables real server-side invalidation and works with several workers. Cost: one row and a read per authenticated request |

Security/usability trade-offs to accept explicitly: a 30-minute idle timeout will occasionally
interrupt a pharmacist between customers (60 minutes is a defensible alternative); a session
cookie forces a new login after the browser closes; server-side sessions add a database read on
every authenticated request. The alternative - long-lived, refreshable tokens - is more convenient
and materially weaker, so it is not recommended.

## 3. HTTP contract

| Endpoint | Auth | CSRF | Query params | Success | Errors |
|---|---|---|---|---|---|
| `GET /api/v1/auth/csrf/` | none | not required | none | **204 No Content**, `csrftoken` cookie set, no body | 405 for other methods, 400 unsupported parameter |
| `POST /api/v1/auth/login/` | none | **required** | none | 200 `{"id", "email"}`, session cookie set | 400 validation, 401 `authentication_failed` (identical for unknown email), 403 `csrf_failed`, 400 unsupported parameter |
| `POST /api/v1/auth/logout/` | required | **required** | none | 204, session flushed server-side | 403 `not_authenticated`, 403 `csrf_failed`, 400 unsupported parameter |
| `GET /api/v1/auth/me/` | required | not required | none | 200 `{"id", "email"}` | 403 `not_authenticated`, 400 unsupported parameter |

`me` returns only the requester's own `id` and `email`: no password hash, no groups, no chain.

Request flow: `GET csrf` -> `POST login` (proxy adds `X-CSRFToken`) -> cookies set -> `GET me` ->
`POST logout` (proxy adds `X-CSRFToken`) -> session flushed.

## 4. Backend files

| File | Change |
|---|---|
| `config/api_params.py` | **new**: `QueryParameterAllowListMixin`, `SERVER_CONTROLLED_PARAMETERS`, and the query-parameter error constructors, moved from the inventory app |
| `apps/inventory/api/params.py`, `apps/inventory/api/errors.py` | re-export the moved names; `SEARCH_MAX_LENGTH` stays in `params.py` |
| `apps/accounts/api/__init__.py` | new package |
| `apps/accounts/api/serializers.py` | `LoginSerializer` (email + password), `MeSerializer` (id + email) |
| `apps/accounts/api/views.py` | `CsrfView`, `LoginView`, `LogoutView`, `MeView`; login and logout wrapped in `csrf_protect` |
| `apps/accounts/api/urls.py` | the four routes |
| `config/urls.py` | `api/v1/auth/` included unconditionally (auth is not inventory-gated) |
| `apps/accounts/management/commands/create_dev_user.py` | refuses when `DEBUG` is false; reads `DEV_USER_EMAIL` / `DEV_USER_PASSWORD`; creates or updates; never prints the password |
| `apps/accounts/apps.py` | fail-closed validation of `DEV_USER_CHAIN_ID` at start-up |
| `config/settings.py` | the D4 cookie settings; `DEV_USER_CHAIN_ID` |
| `backend/.env.example` | `DEV_USER_EMAIL`, `DEV_USER_PASSWORD=` (empty), `DEV_USER_CHAIN_ID` |

## 5. Frontend files

| File | Change |
|---|---|
| `frontend/package.json`, `package-lock.json` | pinned versions; scripts: `dev`, `build`, `test`, `gen:types`, `check:types` |
| `frontend/next.config.ts` | the same-origin proxy rewrite (D4) |
| `frontend/src/middleware.ts` | reads the `HttpOnly` `csrftoken` cookie server-side and sets `X-CSRFToken` on proxied requests (D4.1) |
| `frontend/src/lib/strings.ts` | every user-visible string, in one module (Q10) |
| `frontend/src/lib/api.ts` | one fetch wrapper: `credentials: "include"`, parses `{detail, code}`, never logs the password |
| `frontend/src/lib/auth.ts` | `getCsrf`, `login`, `logout`, `me` |
| `frontend/src/app/login/page.tsx` | the form: idle, pending, wrong password, validation error, network error |
| `frontend/src/app/page.tsx` | placeholder protected page: the signed-in email and a logout button |
| `frontend/src/api/schema.d.ts` | generated types, committed; drift checked in CI |
| `frontend/scripts/check-api-types.mjs` | regenerates into a temporary file and fails when it differs from the committed one |

## 6. Tests required in batch B

Backend (these need a live database, unlike batch A):

1. `csrf`: anonymous; returns **204 with an empty body**; sets a cookie whose flags are
   `HttpOnly`, `SameSite=Lax`, `Secure` under `DEBUG=False`; `POST` -> 405; any query parameter ->
   400.
2. `login`: correct credentials -> 200 and a session cookie; wrong password -> 401
   `authentication_failed`; **unknown email -> the same status and the same body**; missing field
   -> 400 `validation_error`; no CSRF token -> 403 `csrf_failed`; any query parameter -> 400; the
   response never contains the password or its hash.
3. `logout`: -> 204 and the session is really gone (a following `me` is 403); anonymous -> 403; no
   CSRF -> 403; the old session cookie cannot be replayed after logout.
4. `me`: -> 200 with only `id` and `email`; anonymous -> 403 `not_authenticated`; one user's
   credentials never return another user's data.
5. `create_dev_user`: refuses when `DEBUG` is false; refuses without `DEV_USER_PASSWORD`; refuses a
   password that fails the validators; creates the user with a hashed password; safe to run twice;
   prints the email but never the password.
6. `DEV_USER_CHAIN_ID`: a mismatch with the inventory chain stops start-up; a match passes.
7. Cookie settings: with `DEBUG=False`, both cookies are `Secure`; with `DEBUG=True` they are not.
8. The moved allow-list: every existing inventory query-parameter test still passes unchanged.

Frontend:

9. The strings module is the only place with user-visible text (a test over `src/`).
10. The login form renders its four states from a mocked API client.
11. The middleware sets `X-CSRFToken` from the cookie and does not set it when the cookie is absent.

**Local consequence, stated honestly:** the backend tests are `django_db`, so they need a running
PostgreSQL. It is running (G6 approved, 2026-12-07), so the full suite is green locally; without it
they error exactly like `tests/test_health.py` does.

## 7. Gates

1. ~~Owner sign-off on D1-D6~~ - **given 2026-12-07**.
2. ~~G6: start PostgreSQL and run `migrate`~~ - **given and executed 2026-12-07**.
3. **D7:** explicit approval before any brute-force protection is implemented.
4. **D8:** explicit approval before any session-lifetime setting is changed; the G4 gate for the
   `frontend/` npm dependencies (the exact list is presented before installing).
5. The usual per-PR gates: implement, independent read-only review, commit, push and PR, CI, merge.

## 8. Out of scope

Registration, password reset, roles and permissions beyond `IsAuthenticated`, tenancy and RLS (P4),
the branch and product views (batch C), Playwright and the Compose `web` service (batch D), any
change to the batch A data contract, and D7/D8 until approved.

## 9. Estimate

5 working days: backend auth and its tests 1.5, frontend skeleton and login 2, tooling and type
drift check 0.5, review and CI 1.
