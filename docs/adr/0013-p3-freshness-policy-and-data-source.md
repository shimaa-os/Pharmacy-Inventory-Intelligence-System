# ADR-0013: P3 freshness policy (Q22), fixture data source, evaluation time and development login

## Status
Accepted - 2026-11-20, owner approval of decisions 1 to 4 and clarifications A to E below, given during
the P3 planning review, and of clarifications F1 to F5, given in the review of the first P3 plan draft.
Clarifications G1 to G7, given on 2026-11-21 after the review of the measurement of the fixture data, and
H1 to H11, given on 2026-11-21 in the review of the remaining planning items, are also owner decisions.
The batch B decisions D1 to D6, given on 2026-12-07 in the review of
`docs/design/P3_BATCH_B_PLAN.md`, are owner decisions with the additions recorded here. D7 and D8
were **approved with modifications on 2026-12-07** in the follow-up review of the same day; their
approved text is recorded here.
ADR-0007 is not edited: this ADR resolves Q22 (the freshness gap that Q5 left open) and adds the P3
decisions. Everything under "Measured evidence" and "Not decided" is **not** an owner decision.

## Context
P3 shows stock with freshness badges before the database exists (Q11, ADR-0007: P3 before P4, on a
stable API contract). Q5 (ADR-0007) decided "24h fresh, >72h stale, none is unknown" and left 24-72h
undefined; that is Q22. The domain `FreshnessPolicy` has no default value (ADR-0005) and
`assess_freshness` was only a contract planned for P5. P3 depends on Q22 because the UI has to show
a status for every observation. There are no product or inventory tables before P4, and P2 produces
synthetic CSV files.

## Decision

### Owner-approved decisions
1. **Freshness policy (Q22).**
   - `age <= 24 hours`: `fresh`.
   - `age > 24 hours`: `stale`.
   - Missing or invalid `as_of`: `unknown`.
   - A future timestamp is never `fresh` (see C).
   - The API enum stays `fresh | stale | unknown`. There is no `aging` and no fourth state.
   - The 72-hour threshold is not part of the P3 classification. Any future use of it is recorded
     separately and does not change the P3 contract.
2. **Data source and architecture.** Read-only DRF endpoints backed by the P2 fixture CSV files:
   P2 CSV files -> file repository adapter -> application and domain services -> DRF API -> Next.js.
   - File reading is isolated in the adapter. Business rules and freshness evaluation stay outside the
     frontend.
   - No P2 generator module is imported in production application or API paths.
   - No product or inventory database model is added before P4.
   - The response shapes must be usable by a database adapter in P4 without changing what the frontend
     receives.
   - Existing domain abstractions are reused; business logic is not duplicated.
   - The fixture output is generated with the existing P2 management command into the git-ignored
     `synthetic_output/` directory.
3. **Evaluation time.** The server decides the time against which freshness is evaluated: the system
   clock in normal mode, and in demo mode an explicit server-controlled demo `evaluation_time` setting
   (F2; the first wording of this decision named the fixture's `reference_time` for demo mode, and F1
   and F2 refine it). The frontend never chooses or overrides it. `reference_time` (a property of the
   generated dataset, ADR-0011) and `evaluation_time` (the instant of an evaluation) stay distinct
   concepts. How each time is obtained is documented, and the behavior is testable and deterministic.
4. **Authentication.** Real Django session authentication with one development user. Development and
   demo only; no registration and no password reset.

### Clarifications approved with the decisions
- **A. Freshness moves from P5 to P3.** `assess_freshness` with the Q22 rule is implemented in P3.
  The roadmap and the provisional wording in `domain/freshness.py` are updated accordingly.
- **B. Where the 24-hour value lives.** The domain has no default value (ADR-0005). The caller passes
  the policy. In P3 it is one global setting read by the API layer. Per-chain configuration (Q5) needs
  P4 storage.
- **C. Future and invalid timestamps.** An `as_of` later than the evaluation time gives `unknown` with
  an observable issue code (`future_as_of`), with zero clock-skew tolerance. A timezone-naive `as_of`
  is invalid and gives `unknown`. The assessment carries the issue.
- **D. The 72-hour threshold** stays outside the P3 freshness classification (decision 1).
- **E. Settings.** The demo mode and the path of the fixture output are set by environment variables.
  The development user needs a migrated database; any database connection or migration needs the
  owner's explicit approval at that point.
- **F1. The fixture `reference_time`.** P3 has an explicit configuration for it. The P2 manifest,
  the generator and the golden files are not modified. Tests verify that the configured value is
  consistent with the selected fixture profile.
- **F2. The demo evaluation time.** An explicit, server-controlled demo `evaluation_time` setting,
  defaulting to the end of `period_end`, so that the demo can show fresh and stale snapshots where the
  fixture data supports that distinction. `reference_time` and `evaluation_time` stay separate; the
  plan documents exactly how each value is obtained; P2 data and generation are not modified; the
  frontend never overrides either value. Deterministic tests cover fresh, stale and unknown results, and
  verify that the chosen demo evaluation time produces at least one fresh and one stale snapshot. If the
  fixture cannot support that, the limitation is reported and P2 is not changed.
- **F3. The fixture source.** An explicit setting selects the dataset; the default is the clean data.
  The defective data may be selected only through an explicit development or demo configuration, and is
  never used by default or in production.
- **F4. Future `as_of`.** Unit tests are sufficient, because the P2 fixture contains no future snapshot
  `as_of`.
- **F5. Negative quantities.** The UI hint for a negative quantity is deferred; it is not a P3
  requirement.
- **G1. F2 accepted.** The default clean demo may show only fresh snapshots. P2 is not modified to
  create stale data. The defective dataset is selected explicitly to demonstrate the stale and unknown
  states. The Playwright smoke test uses the defective dataset and verifies all three freshness states.
- **G2. Time constants.** The fixture profile's `reference_time` and the demo `evaluation_time` are
  fixed constants in the settings. Consistency tests compare them with the actual P2 fixture output.
  P3 does not reproduce P2 generator logic and does not calculate these values at run time.
- **G3. Start-up guards and setting names.** The proposed setting names are approved.
  `INVENTORY_DATASET=defective` is allowed only when `FRESHNESS_MODE=demo`. `FRESHNESS_MODE=demo` is
  rejected when `DEBUG` is false.
- **G4. Planning baseline.** The tooling, endpoints, batches and disclaimer of the P3 plan are the
  approved planning baseline, subject to the per-batch review and approval gates, and to explicit
  approval before any dependency is added or any implementation starts.
- **G5. Remaining proposals.** `invalid_as_of` is the issue code for a timezone-naive `as_of`. The
  proposed module layout is approved, subject to inspecting the existing architecture first. A
  `create_dev_user` management command reads its password from an environment variable and refuses to
  run when `DEBUG` is false.
- **G6. Authentication in batch B.** Login, logout and `me` are implemented in batch B. Batch A stays
  fully database-free. The owner's explicit approval is requested before batch B runs PostgreSQL or
  migrations.
- **G7. The unknown-state test.** The strategy is deterministic: the fixture profile and the seed are
  pinned for the integration and smoke tests; the tests verify that all three freshness states are
  present; they do not rely on unspecified random generation behavior; if a future generator change
  removes the unknown case, the test reports that explicitly. P2 is not changed to increase the number
  of unknown rows.
- **H1. A missing freshness state.** The integration test fails; it does not skip. Its failure message
  names the missing state, the pinned fixture profile and seed, and the counts found for fresh, stale
  and unknown.
- **H2. Start-up checks and the demo configuration.**
  - An invalid or timezone-naive configured timestamp prevents start-up with a clear configuration
    error.
  - The profile in the manifest must match the configured profile; a mismatch prevents start-up.
  - The demo settings have no effect in normal mode.
  - The API ignores or rejects a time or dataset parameter supplied by the client (settled by H4: it
    rejects). The server is the only authority for the evaluation time and the dataset selection.
  - There is no silent fallback to another profile, dataset or time.
- **H3. No diagnostic metadata in the API responses.** `mode`, `evaluation_time`, `reference_time` and
  `dataset` are not added to the API responses in batch A. The frontend needs `as_of` and `freshness`.
  Tests verify the server configuration and the fixture selection directly, without expanding the
  public API contract. Diagnostic metadata stays a possible future proposal, to be made with a
  concrete use case; it is not an implementation decision.
- **H4. Client-supplied time or dataset parameters are rejected.** The API returns HTTP 400 Bad Request
  when the client supplies an unsupported `time` or `dataset` parameter. It does not ignore them
  silently. The server remains the only authority for the dataset selection and the evaluation time.
  The behavior is documented and tested.
- **H5. The snapshot `issue` field stays.** `issue` is kept in the snapshot response as a nullable,
  stable enum with the values `missing_as_of`, `invalid_as_of` and `future_as_of`, and `null` when
  there is no issue. The response does not expose raw exceptions, filesystem paths or internal
  implementation details. The enum is documented in OpenAPI and each applicable case is tested. H5
  extends C, which named `future_as_of` and `invalid_as_of`, with `missing_as_of`.
- **H6. Malformed `as_of` values.** An unparsable or malformed `as_of` value maps to `invalid_as_of`.
  `future_as_of` is kept for a valid timestamp that is in the future.
- **H7. The rejected query parameters.** The API rejects all of the following query parameters with
  HTTP 400: `time`, `dataset`, `evaluation_time`, `reference_time` and `mode`. The server remains the
  only authority for these settings. Each parameter is documented and tested explicitly. H7 extends
  H4, which named `time` and `dataset`.
- **H8. Unknown query parameters are rejected.** For each read-only data endpoint, all documented and
  supported query parameters are explicitly allowed, and the five server-controlled parameters of H7
  stay rejected. Any other unrecognized query parameter is rejected with HTTP 400, with a consistent
  error response that exposes no internal details. The behavior is documented and tested:
  1. a valid supported parameter still works;
  2. each H7 parameter is rejected;
  3. an arbitrary unknown parameter (for example `foo`) is rejected;
  4. a misspelled supported parameter is rejected.
  The complete list of allowed query parameters of each endpoint is listed before implementation, so
  that valid pagination and filtering parameters are not rejected by accident.
- **H9. The allowed query parameters (the list H8 required).**
  - `GET /api/v1/branches/`: none.
  - `GET /api/v1/products/`: `page`, `page_size`, `search`.
  - `GET /api/v1/inventory/snapshots/`: `branch`, `page`, `page_size`.
  Every other query parameter is rejected with HTTP 400 (H8).
- **H10. Details of the query parameters.**
  - `format` is rejected with HTTP 400. The API is JSON-only.
  - `page_size` is allowed with a **default of 50** and a **maximum of 200** (batch A review,
    2026-12-06). A value of 0, a non-numeric value or a value above the maximum returns HTTP 400;
    nothing is clamped silently.
  - `search` is a case-insensitive substring match on the product name, limited to **100 characters**
    (batch A review, 2026-12-06). A longer value returns HTTP 400 and is never truncated.
  - `branch` is required for the inventory snapshots. A missing `branch` returns HTTP 400.
  - An invalid value of a supported query parameter returns HTTP 400 in the consistent API error
    format, including a page number beyond the available range.
- **H11. The authentication endpoints.** H8 stays scoped to the read-only data endpoints of batch A.
  The query-parameter policy of the authentication endpoints is defined and approved during batch B
  planning, before those endpoints are implemented. **Closed by D1 on 2026-12-07:** no query
  parameters at all, and every parameter, including `format`, is rejected with HTTP 400 using the same
  allow-list as the read-only endpoints. The allow-list mixin and the query-parameter error
  constructors move to `config/api_params.py`, and `apps/inventory` re-exports them.

### Batch B decisions approved on 2026-12-07

The full analysis, options and trade-offs are in `docs/design/P3_BATCH_B_PLAN.md`, sections 2 and 3.
This list is the decision record; the plan is the reasoning.

- **D1 (closes H11).** The four authentication endpoints accept no query parameters. Same allow-list
  and same HTTP 400 error format as H8/H10. The allow-list mixin and its three error constructors move
  from `apps/inventory/` to `config/api_params.py`; the inventory modules re-export the names.
- **D2. The development user's settings.** `DEV_USER_EMAIL` (default `dev@example.com`) and
  `DEV_USER_PASSWORD` (**no default**). `create_dev_user` refuses to run when `DEBUG` is false, refuses
  without the password, never prints or writes it, and requires a password that passes Django's
  configured validators. `backend/.env.example` documents `DEV_USER_PASSWORD=` with an empty value.
- **D3. `DEV_USER_CHAIN_ID`.** The development user's chain is an environment setting, validated at
  start-up against the configured inventory chain. A mismatch is fail-closed: `ImproperlyConfigured`
  at start-up, no fallback, no warning-only mode, no silent default. P4 replaces it with real tenancy.
- **D4. Same-origin, cookies and HTTPS.** The browser talks only to the Next.js origin; the Next.js
  server proxies `/api/*` to Django, in development **and** in production. No CORS dependency. Session
  and CSRF cookies are `HttpOnly=True` and `SameSite=Lax`, with `Secure=True` when `DEBUG` is false.
  HTTPS terminates at the proxy in front of Django, and `SECURE_PROXY_SSL_HEADER` is configured when
  that proxy is added (a batch D gate). A test asserts that `DEBUG=False` implies `Secure=True` for
  both cookies.
- **D4.1. Sending the CSRF token with an `HttpOnly` CSRF cookie.** Because JavaScript cannot read the
  cookie and D5 forbids returning the token in a body, the same-origin proxy reads the `csrftoken`
  cookie **on the server** and sets `X-CSRFToken` on the request it forwards to Django. Django still
  performs its normal double-submit and `Origin`/`Host` checks. `SameSite=Lax` keeps the cookie off
  cross-site `POST`s; the `Origin` check is an independent second guard; token rotation at login needs
  no client code because the proxy re-reads the cookie on every request. The honest cost is that the
  proxy becomes security-relevant, so the flow is tested through the proxy; `HttpOnly` here is
  defence in depth, not a fix for a vulnerability, and the flag is not weakened.
- **D5. `GET /api/v1/auth/csrf/`.** GET only, `AllowAny`, **204 No Content** with no response data; it
  exists only to set the `csrftoken` cookie. Any other method is `405 method_not_allowed`; any query
  parameter is HTTP 400. It never returns the token.
- **D6. Failed-login responses.** Wrong credentials give 401 `authentication_failed`; missing or
  malformed fields give 400 `validation_error`; an anonymous `me` gives 403 `not_authenticated`.
  An unknown email and a wrong password are indistinguishable: same status, same code, same message
  and comparable timing. The implementation relies on `ModelBackend` hashing the password even when
  the user does not exist, and a test asserts identical status and body rather than adding a second
  dummy hash.
- **D6.1. The HTTP contract.** `login` returns 200 `{id, email}` and sets the session cookie; `logout`
  returns 204 and flushes the session server-side; `me` returns 200 `{id, email}` and nothing else.
  `login` and `logout` require CSRF; `csrf` and `me` do not. The endpoint table is plan section 3.
- **D7. Login brute-force protection (approved with modifications).** A custom failed-attempt
  throttle on login: only failed authentications count (never successful ones), with
  **5 failures / 15 minutes per account** and **50 / 15 minutes per IP**. Every counter has a TTL,
  the response is `429 throttled` with `Retry-After`, and there is no permanent lockout. The account
  key is a SHA-256 of the normalized email; the IP key is `REMOTE_ADDR`. `X-Forwarded-For` is never
  read until a trusted proxy is configured explicitly. Production (`DEBUG=False`) must use a shared
  cache: `manage.py check` refuses `LocMemCache`, and deployments run it before starting. Redis is
  not added; a shared cache (and any new
  infrastructure) needs a separate approval. DRF's cache operations are not atomic across processes,
  which is documented as a bounded race, not a bypass of an account limit.
- **D8. Session lifetime (approved with modifications).** A 30-minute idle timeout
  (`SESSION_COOKIE_AGE=1800`; each authenticated request slides the server-side expiry inside the
  session authenticator, so `SESSION_SAVE_EVERY_REQUEST` stays off and public endpoints remain
  database-free), an **independent 8-hour
  absolute lifetime** stored as `login_at` in the session and enforced by the session authenticator
  on every authenticated request, database-backed sessions, server-side flush on logout,
  session-key rotation at login, a browser-session cookie with `HttpOnly`, `SameSite=Lax` and
  `Secure` when `DEBUG` is false, and no refresh tokens. Expired absolute lifetime returns
  **401 `session_expired`**; a session without `login_at` is treated as expired. Anonymous
  requests keep the documented `403 not_authenticated`. The frontend redirects to login on either
  response, and only `401` shows the session-expired message.

### Measured evidence (results of one measurement, not decisions and not business rules)
Measured on 2026-11-21 for the fixture profile with seed 20260401 (period 2026-04-01 to 2026-04-30). The
details, the method and the limits are in the P3 plan, section 7.1. They describe this profile and this
seed only.

| Dataset | At the demo `evaluation_time` (2026-04-30T21:00:00Z) |
|---|---|
| clean (152 snapshots) | 152 fresh, 0 stale, 0 unknown |
| defective (152 snapshots) | 97 fresh, 53 stale, 2 unknown |

- The generator's `reference_time` is 2026-05-05T21:00:00Z. At that time no snapshot of either dataset is
  fresh, which is why the demo `evaluation_time` is a separate setting (F2).
- All 38 files of the stored P2 golden manifest matched (0 mismatches).
- Environment: Windows, Python 3.14.10, the project environment synchronized from the existing lock file.

### Not decided (open; proposals live in the P3 plan)
- Diagnostic metadata in the API responses: not approved (H3); only a possible future proposal with a
  concrete use case.
- The start of batch A, and every dependency, which need the owner's explicit approval.
- The frontend npm dependencies: the exact package list with versions was approved on 2026-12-07 and
  is installed exactly as approved (plan section 5).
- A shared cache for production login throttling (D7). The settings accept `CACHE_URL`, but adding
  Redis or any other service needs a separate approval and is not part of batch B.
- The Docker `Africa/Cairo` check is carried over from P2 (ADR-0012) and stays a P3 item.

## Alternatives
- **Q22 (1):** a fourth `aging` state or a second threshold. Not chosen: it would change the API
  contract and leave a rule half-open in the UI.
- **Data source (2):** mocks in the frontend or hand-written fixtures. Not chosen: they would not
  exercise a real API contract or the server-side freshness rule.
- **Evaluation time (3):** a time sent by the frontend. Not chosen: the client must not decide a
  business input.
- **Authentication (4):** a UI-only login stub. Not chosen: the session cookie flow is the risky part
  to test early (D3).
- **Clean demo data (G1):** changing P2 so that the clean data contains stale or unknown snapshots.
  Not chosen: P2 stays unchanged and the defective dataset is selected explicitly.
- **Fixture times (G2):** computing them at run time from the manifest or the generator's rules. Not
  chosen: it would copy generator logic into P3.
- **A missing state (H1):** skipping the test with a message. Not chosen: a skip can pass unnoticed.
- **Diagnostic metadata (H3):** stating the mode, the times and the dataset in every response. Not
  chosen: the frontend does not need it and it would widen the public API contract.
- **Ignoring client-supplied parameters (H4):** accepting the request and dropping the parameter. Not
  chosen: it would hide a client mistake and suggest that the client can influence the server's
  choice.
- **Ignoring unknown query parameters (H8):** the DRF default. Not chosen: a misspelled parameter would
  be dropped silently and the client would get an unfiltered answer without knowing it.
- **Allowing `format` (H10):** the DRF default. Not chosen: the API is JSON-only.
- **An out-of-range page as 404 (H10):** the DRF default. Not chosen: every problem with a query
  string gets the same HTTP 400 and the same error format.
- **The `issue` field (H5):** leaving it out, or returning a message or an exception text. Not chosen:
  the validation problem must be observable (C), and a free text could expose internal details; a
  stable enum cannot.

## Consequences
- The 24-72h range is `stale`, so the 72-hour threshold has no effect in P3.
- P5 reuses the P3 freshness function instead of implementing it.
- P3 adds an adapter that P4 replaces; the frontend-facing response shapes are the stable part.
- Q22 is closed by this ADR. The Q5 per-chain configuration stays a P4 matter.
- Every snapshot of the clean fixture dataset has the same `as_of` (measured, plan section 7.1), so the
  clean demo shows only fresh stock, and the stale and unknown cases need the defective dataset (G1).
- The unknown state of the defective fixture rests on 2 snapshots. The test strategy of G7 makes a
  change in P2 visible instead of silent.
- The public API contract of batch A carries no diagnostic metadata (H3). The configuration and the
  fixture selection are checked by tests and by the start-up checks of H2, not through the API.
- A request with any of the five parameters of H7 fails with HTTP 400 (H4, H7), so a client that tries
  to choose the time, the dataset or the mode learns about it at once.
- Every `unknown` snapshot carries an issue (`missing_as_of`, `invalid_as_of` or `future_as_of`), and
  `fresh` and `stale` snapshots have `issue` null (H5, plan section 4.1). This changes the first row of
  the rule table of the first plan drafts, which gave a missing `as_of` no issue.
- Every endpoint has an explicit allow-list of query parameters (H8). A parameter that is not on it,
  including a misspelled one, fails with HTTP 400. The allow-list and the documented parameters must
  agree, so a new supported parameter is added to both.
- The snapshot endpoint needs `branch`: a request without it fails with HTTP 400 (H10). A page beyond
  the available range is HTTP 400 and not the DRF default 404, and `format` is HTTP 400.
- The batch B authentication endpoints have no query parameter (D1). The public contract of batch B is
  the plan's section 3 table; `me` returns only `id` and `email`.
- Batch B is same-origin only (D4). Production must keep the same shape; adding CORS later would be a
  contract change, not a configuration tweak.
- An `HttpOnly` CSRF cookie moves the "attach the token" step into our proxy (D4.1). The proxy is
  therefore security-relevant and is covered by a test that the token is set from the cookie and not
  set when the cookie is absent.
- `create_dev_user` cannot run against production settings (D2), and a `DEV_USER_CHAIN_ID` mismatch
  stops start-up (D3). Both are fail-closed by design.
- Login throttling (D7) counts only failures and expires its counters, so it slows guessing without
  creating a permanent lockout. Production refuses a per-process cache, so multi-worker deployments
  need a shared cache before they can start; development keeps `LocMemCache`.
- Sessions expire after 30 idle minutes and, independently, 8 hours after login (D8). The absolute
  clock is wall-clock time: system clock changes shift the boundary.
