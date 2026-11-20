# P3 implementation plan - Basic UI prototype

**Status: DRAFT, for owner review. P3 has not started.** Sections 2, 3 and 7 record decisions the owner
approved on 2026-11-20 ([ADR-0013](../adr/0013-p3-freshness-policy-and-data-source.md)). Everything
marked **proposal** is not approved. Section 9 lists what needs the owner's decision before batch A.
This document is not an ADR and changes no accepted ADR.

Related documents: [ADR-0013](../adr/0013-p3-freshness-policy-and-data-source.md),
[ADR-0005](../adr/0005-framework-independent-domain.md),
[ADR-0006](../adr/0006-fixed-technology-stack.md),
[ADR-0007](../adr/0007-p0-business-rules-and-scope.md),
[ADR-0008](../adr/0008-architecture-decisions-d1-d6.md),
[ADR-0011](../adr/0011-p2-synthetic-data-design-decisions.md),
[ADR-0012](../adr/0012-p2-implementation-decisions.md),
[ARCHITECTURE_PROPOSAL.md](../ARCHITECTURE_PROPOSAL.md) sections 5 and 8,
[IMPLEMENTATION_ROADMAP.md](../IMPLEMENTATION_ROADMAP.md).

Terms: **approved** = approved by the owner; **proposal** = suggested here, not approved.

## 1. Scope

In scope (roadmap P3): a Next.js + TypeScript app with a development login, a branch and product list,
a stock view with freshness badges, empty and error states, and API client types generated from the
OpenAPI schema; read-only API endpoints behind it; the freshness rule (Q22); the carried-over check that
`Africa/Cairo` is available in the Docker image (ADR-0012).

Out of scope: product or inventory database models and any migration for them (P4), tenancy, roles and
`Membership`, RLS, coverage, forecasts, alerts and alternatives (P5 to P7), registration and password
reset, per-chain configuration, and any change to the P2 generator or its golden files.

Constraints that apply (ADR-0007): internal demo (Q1: correctness and clarity over polish); English
first with all UI strings in separate files (Q10); the disclaimer "decision support, not clinical
advice" (Q16); the UI holds no business logic.

## 2. Approved decisions (ADR-0013)

| # | Decision |
|---|---|
| 1 | Freshness (Q22): age <= 24 h is `fresh`, age > 24 h is `stale`, a missing or invalid `as_of` is `unknown`. The enum stays `fresh | stale | unknown`. The 72-hour threshold is not part of the P3 classification |
| 2 | Read-only DRF endpoints over the P2 fixture CSV files, through a replaceable adapter: CSV files -> file repository adapter -> application and domain services -> DRF API -> Next.js. No generator import in production paths; no product or inventory models before P4; response shapes must survive a P4 database adapter |
| 3 | Evaluation time is chosen by the server: the system clock in normal mode, an explicit demo `evaluation_time` setting in demo mode (F2; the first wording named the fixture's `reference_time`). The frontend never sets it. `reference_time` and `evaluation_time` stay distinct |
| 4 | Real Django session authentication, one development user, development and demo only, no registration, no password reset |
| A | `assess_freshness` moves from P5 to P3; roadmap and provisional domain wording are updated |
| B | The 24 h value is one global setting passed to the domain by the caller (no domain default) |
| C | `as_of` later than the evaluation time gives `unknown` plus the issue code `future_as_of`, zero tolerance; a timezone-naive `as_of` is invalid and gives `unknown` |
| D | The 72 h threshold stays outside P3 |
| E | Demo mode and the fixture path come from environment variables; the development user needs a migrated database, which needs separate approval |
| F1 | An explicit P3 configuration holds the fixture `reference_time`. The P2 manifest, generator and golden files are not modified. Tests verify the value against the selected fixture profile |
| F2 | An explicit, server-controlled demo `evaluation_time` setting, defaulting to the end of `period_end`. It is separate from `reference_time`; how each is obtained is documented (section 4.2); P2 is not modified; the frontend overrides neither. Deterministic tests cover fresh, stale and unknown, and verify at least one fresh and one stale snapshot, or the limitation is reported (section 7) |
| F3 | An explicit fixture source setting, default clean. The defective data only through an explicit development or demo configuration; never by default or in production |
| F4 | Unit tests are sufficient for a future `as_of` (the P2 fixture has none) |
| F5 | The negative-quantity UI hint is deferred; not a P3 requirement |

The fixture is generated with `generate_synthetic_data --profile fixture --out synthetic_output/...`
(git-ignored). The generator produces files only and needs no database.

## 3. Architecture (decision 2) and proposed module placement

```
backend/domain/freshness.py      the rule: assess_freshness, FreshnessIssue (stdlib only, ADR-0005)
backend/apps/inventory/          adapter, services and API; no model is added before P4
    repository.py                file repository adapter: the only code that reads the CSV files
    services.py                  joins rows, calls the domain, builds the response data
    api/                         serializers, views, urls (read-only)
```

Module names are **proposals**; the approved parts are the layering and the rules in decision 2.

- The adapter returns plain typed rows (for example frozen dataclasses). The service and the views do not
  know that files exist, so a P4 database adapter replaces only `repository.py`.
- The adapter reads CSV output by path. It does not import `apps.datagen`. A static test (an AST check like
  the one in `tests/datagen/test_allowlist.py`) proves that nothing in `apps/inventory` imports the
  generator, and that the generator's only outside importer is still its management command.
- The domain stays pure: `assess_freshness(observation, now, policy)` takes `now` and the policy as
  arguments, reads no clock and no setting. The existing types (`StockObservation`, `FreshnessPolicy`,
  `FreshnessAssessment`, `FreshnessStatus`) are reused; `FreshnessAssessment` gets an optional issue
  field (clarification C). The "provisional" docstring is rewritten, and the tests that pin the types are
  updated in the same batch.
- Product ids are opaque strings (ADR-0005). The P2 business keys (`chain-01`, `branch-01-07`, ...) are
  used as they are; the choice of permanent keys stays a P4 decision.

### 3.1 P2 files the adapter reads (columns as written by the generator)

| File | Columns used |
|---|---|
| `chains.csv` | `chain_id`, `name` |
| `branches.csv` | `branch_id`, `chain_id`, `name` |
| `products.csv` | `product_id`, `chain_id`, `name`, `dosage_form`, `route` |
| `inventory_snapshots.csv` | `chain_id`, `branch_id`, `product_id`, `quantity`, `as_of`, `received_at`, `source` |

Timestamps in the files are UTC ISO 8601 with a `Z` suffix. The adapter reports a malformed value as an
invalid `as_of` (so the domain returns `unknown`); it never raises for bad data. `assortment.csv` is not
needed by the P3 views and is not read.

## 4. Freshness rule and evaluation time

### 4.1 The rule (decisions 1, B, C)

| Input | Status | Issue |
|---|---|---|
| `as_of` missing, empty or unparsable | `unknown` | none (the data is simply missing) |
| `as_of` timezone-naive | `unknown` | `invalid_as_of` |
| `as_of` later than the evaluation time (zero tolerance) | `unknown` | `future_as_of` |
| `0 <= age <= max_age` (24 h by default setting) | `fresh` | none |
| `age > max_age` | `stale` | none |

`age = evaluation_time - as_of`; exactly 24 h is `fresh`. Only `fresh` counts as confirmed stock
(`DATABASE_DESIGN.md`). The issue code is carried in the assessment and in the API response so the
validation problem is observable. `future_as_of` is the approved issue code; `invalid_as_of` for the
naive case is a **proposal**.

### 4.2 Two time values and how each is obtained (decisions 3, E, F1, F2, F3)

| | `reference_time` | `evaluation_time` |
|---|---|---|
| Meaning | a property of the dataset: the instant up to which the generator received data (ADR-0011) | the instant at which freshness is evaluated |
| Normal mode | not used for the evaluation | the server system clock, read once per request in the API layer |
| Demo mode | the explicit P3 setting for the selected fixture profile (F1) | the explicit demo setting (F2), default: the end of the business day of the fixture's `period_end` |
| Set by | server configuration only | server configuration or the clock only |

Settings (all names are **proposals**; all come from environment variables, decision E):

| Setting | Meaning | Default |
|---|---|---|
| `FRESHNESS_MODE` | `system` or `demo` | `system` |
| `FRESHNESS_MAX_AGE_HOURS` | the 24 h value of decision B | `24` |
| `INVENTORY_DATA_DIR` | the directory with the P2 output | none (required) |
| `INVENTORY_DATASET` | `clean` or `defective` (F3) | `clean` |
| `INVENTORY_FIXTURE_REFERENCE_TIME` | the fixture's `reference_time`, ISO 8601 UTC (F1) | the value of the fixture profile |
| `FRESHNESS_DEMO_EVALUATION_TIME` | the demo `evaluation_time`, ISO 8601 UTC (F2) | the end of the business day of the fixture's `period_end` |

How each value is obtained, exactly:

- **`reference_time`.** It is not read from the manifest (the P2 manifest has no `reference_time`, and it
  stays unchanged) and it is not computed by the API (that would repeat a generator rule outside the
  generator). It is an explicit configured value. For the fixture profile the generator defines it as the
  end of the `Africa/Cairo` business day of `period_end` (2026-04-30) plus 5 days
  (`REFERENCE_MARGIN_DAYS`). I expect 2026-05-05T21:00:00Z (Cairo is UTC+3 on that date); this is
  derived by hand and is **not yet confirmed by running the generator**. The consistency test below pins
  it.
- **Demo `evaluation_time`.** It is an explicit configured value, supplied as a fixed default for the
  fixture profile (**proposal**: a constant in the settings, not computed at run time). By definition it
  is the end of the business day of `period_end`; I expect 2026-04-30T21:00:00Z, again derived by hand
  and pinned by the test. It is also exactly the `as_of` that the clean snapshots carry (section 7, F2).
- **Normal mode.** The clock is read in the API layer, never in the domain or the service; the service
  and the domain take the time as an argument.

Start-up validation (**proposal**): an invalid or timezone-naive time stops start-up with a clear
message; the profile named in the manifest must equal the configured profile; the demo settings are
ignored in normal mode; `INVENTORY_DATASET=defective` is refused unless `FRESHNESS_MODE=demo`, and demo
mode is refused when `DEBUG` is false, so the defective data and the demo time cannot be used in a
production configuration (F3). The frontend sends no time and no dataset parameter, and the API ignores
any it is sent.

The response states the mode, the `evaluation_time` used, the dataset's `reference_time` (as metadata)
and the dataset selected, so a screenshot or a test can be explained.

Tests (decisions F1 and F2):

1. **Consistency (F1).** For the selected fixture profile, the configured `reference_time` equals the
   profile's `reference_time`, and the default demo `evaluation_time` equals the end of the business day
   of its `period_end`. The test obtains the expected values from the generator's public configuration
   functions; whether a test may import the generator must be checked against the isolation test of
   `tests/datagen/test_allowlist.py` in batch A.
2. **Deterministic rule (F2).** Pure tests with a fixed `now` for fresh, stale and unknown (section 4.1).
3. **Dataset (F2).** On the selected demo dataset at the demo `evaluation_time`, the test counts the
   statuses and requires at least one `fresh` and one `stale` snapshot. See section 7 for what the
   generator code implies for each dataset.

## 5. Authentication (decision 4)

- Django session authentication with one development user, as D3 decided (httpOnly session cookie,
  CSRF). DRF already uses `SessionAuthentication` only and `IsAuthenticated` by default.
- Proposed endpoints (**proposal**): `POST /api/v1/auth/login/`, `POST /api/v1/auth/logout/`,
  `GET /api/v1/auth/me/`, plus a way for the frontend to obtain the CSRF cookie. No registration, no
  password reset.
- The development user is created by a development-only management command or a documented
  `createsuperuser`-style step (**proposal**), never by a migration or fixture with a fixed password. It
  needs a migrated database. Any database connection or migration needs the owner's explicit approval
  when the time comes.
- Roles, `Membership` and the chain scope are not built (P4). Until then the development user is tied to
  one fixture chain by a setting (**proposal**; Q3, one chain per user). Cross-origin handling between the
  Next.js dev server and Django (same-origin proxy or CORS) is a design point for batch B (**proposal**).

## 6. API (proposal, not approved)

Under `/api/v1/`, read-only, JSON, with the generated OpenAPI schema and the consistent error format of
`ARCHITECTURE_PROPOSAL.md` section 5. Every response with stock numbers carries `as_of`, `freshness`
and, when present, the issue code.

| Endpoint | Purpose |
|---|---|
| `GET branches/` | branches of the user's chain |
| `GET products/` | products of the chain, paginated, searchable by name |
| `GET inventory/snapshots/?branch=<id>` | per product: `quantity`, `as_of`, `freshness`, `issue` |

No coverage, forecast, alert or alternative endpoint (P5 to P7). Pagination and the exact fields are
fixed when batch A is reviewed.

## 7. Findings from reading the P2 output, and the owner's decisions

- **F1 (approved).** The manifest has no `reference_time` and stays unchanged. P3 has an explicit
  configured value, verified by the consistency test (section 4.2).
- **F2 (approved with conditions). Result of the check.** A snapshot's `as_of` is the end of the
  business day of its branch's last received report (`branch.py`, `build_branch`). In the clean dataset
  no branch is silent and every report arrives before `reference_time` (late reports are 1 to 3 days,
  the margin is 5), so **every clean snapshot has the same `as_of`: the end of `period_end`**. At the
  default demo `evaluation_time` (the end of `period_end`) every clean snapshot has age 0 and is `fresh`.
  Because all `as_of` values are equal and there is one threshold, no evaluation time can make some of
  them `fresh` and others `stale`. **The clean dataset therefore cannot demonstrate both.** Only the
  defective dataset has other values: the branch that stops reporting (one per chain by default), the
  "very old `as_of`" snapshots (2%) and the missing `as_of` snapshots (1%, `unknown`). By the generator
  code it should give at least one stale and one unknown snapshot at the default demo time, but I
  **could not confirm the counts by running the generator**: the Python available here has no `tzdata`
  (`Africa/Cairo` does not load), and installing it needs the owner's approval. Batch A's dataset test
  (section 4.2, test 3) measures it on the real fixture (seed 20260401). If the defective dataset also
  gives no stale snapshot, that is reported as the limitation and P2 is not changed. This limitation is
  a consequence of the approved F2 and F3, not a new decision. Open question for the owner: is it
  accepted that the default (clean) demo shows only fresh stock, and that the stale and unknown cases
  appear when the defective dataset is selected explicitly?
- **F3 (approved).** The dataset is selected by an explicit setting, default clean. Defective data only
  through an explicit development or demo configuration, never by default or in production. The
  start-up guard in section 4.2 is a **proposal** for enforcing this.
- **F4 (decided).** The P2 snapshots contain no future `as_of` (the P2 "future date" defect applies to
  ledger rows). Unit tests are sufficient.
- **F5 (decided).** The negative-quantity UI hint is deferred and is not a P3 requirement. The API
  passes quantities as they are in the data.

## 7a. Frontend tooling and process (proposal, not approved)

| Item | Proposal |
|---|---|
| Folder | `frontend/` |
| Runtime and package manager | Node LTS with npm; `package-lock.json` committed; exact versions pinned and checked when batch B starts |
| Framework | Next.js (App Router) + TypeScript |
| API types | `openapi-typescript` for types only, plus a small `fetch` wrapper; the OpenAPI schema file is committed and CI fails if schema or types drift from the backend |
| Styling | plain CSS Modules, no UI library |
| UI strings | one strings module, English only (Q10) |
| Tests | a Playwright smoke test; no unit-test framework in P3 |
| CI | a `frontend` job (lint, typecheck, build, drift check) and a job that runs the smoke test against the running backend and frontend |
| Docker | a `web` service in Compose (`ARCHITECTURE_PROPOSAL.md` section 10) and the `Africa/Cairo` check on the API image |
| Disclaimer | one component in the shared layout footer, shown on every page |

Every new dependency, tool and CI job needs the owner's approval before it is added.

## 8. Batches (proposal) and gates

Gates for every PR, as in P2: implement (unstaged), independent read-only review, commit, push and PR,
CI check, merge. Each step needs the owner's explicit go-ahead.

| Batch | Content | Database |
|---|---|---|
| A - backend read API | `assess_freshness` and its tests (the types and the pinned tests change); the file repository adapter; services; read-only endpoints; settings and start-up validation; the OpenAPI schema; the no-generator-import test | none for freshness and the adapter; the auth endpoints need the user table |
| B - frontend skeleton and login | `frontend/`, type generation, the strings module, the session login flow and CSRF handling | needs the migrated database for the development user |
| C - views | branch and product list, stock view with freshness badges, empty and error states, the disclaimer | none |
| D - tests, CI, Docker | Playwright smoke test, CI jobs, the Compose `web` service, the `Africa/Cairo` check, the README section | the smoke test needs the database |

Batch A can be done and tested without a database apart from the login endpoints; those can move to
batch B if the owner prefers to keep A database-free.

## 9. Acceptance criteria for P3

From the roadmap and ADR-0013:

1. Stale and unknown data are visibly distinguished from fresh (see F2 for how this is shown in demo mode).
2. No business logic in the UI: the badge is rendered from the `freshness` field; the frontend contains no
   threshold, no time arithmetic and no way to send an evaluation time.
3. The freshness rule matches section 4.1 in unit tests: 24 h exactly, just above 24 h, missing, naive,
   future, and a very old value; all pure and database-free.
4. The evaluation time follows section 4.2 and is deterministic in tests; the response states the mode,
   the `evaluation_time` used, the dataset's `reference_time` and the dataset selected. The frontend
   cannot override any of them.
5. Nothing under `apps/inventory` imports the generator, and the generator is still imported only by its
   command (static test).
6. No product or inventory model and no migration other than those the P1 skeleton already has.
7. A Playwright smoke test passes: login, branch and product list, stock view with the badges, an empty
   state and an error state.
8. The OpenAPI schema generates without warnings (the existing test) and the generated types match it.
9. `Africa/Cairo` is verified in the Docker image (ADR-0012), as an environment/runtime item.
10. All existing tests and CI jobs still pass; the P2 golden files, the P2 manifest and the generator are
    unchanged.
11. The consistency test passes: the configured `reference_time` and the default demo `evaluation_time`
    match the selected fixture profile (F1).
12. On the selected demo dataset the demo `evaluation_time` yields at least one `fresh` and one `stale`
    snapshot, or the limitation is reported to the owner and P2 is not changed (F2).
13. The default dataset is clean, and the defective dataset cannot be selected by default or in a
    production configuration (F3).

## 10. Risks

- **The default (clean) demo shows only fresh stock (F2).** Every clean snapshot has the same `as_of`.
  Mitigation: select the defective dataset explicitly for the stale and unknown cases, and the
  dataset test in batch A.
- **Contract drift at P4.** Mitigation: the adapter boundary, the response shapes fixed in batch A, and
  the committed schema with a drift check.
- **Cookie and CSRF handling between two origins** is the part most likely to cause rework. Mitigation:
  tested in batch B with the real session flow.
- **Scope creep** into P5 (coverage, forecasts). Mitigation: the endpoint list in section 6 and the
  out-of-scope list in section 1.
- **Dependencies.** Node, Next.js, Playwright and the type generator are new; each needs approval.

## 11. Open items that need the owner's decision before batch A

1. F2: confirmation that the default (clean) demo shows only fresh stock, and that the stale and
   unknown cases need the defective dataset (section 7).
2. How the two default times are supplied: a constant in the settings (proposed in section 4.2) or
   another way.
3. The start-up guards for the defective dataset and the demo mode (section 4.2), and the setting names.
4. The tooling and process of section 7a, the endpoint list of section 6 and the batch plan of section 8.
5. The other names marked **proposal** (the `invalid_as_of` code, the module layout, the development user
   step).
6. Whether the login endpoints are in batch A or batch B, and approval for the database use that the
   development user needs.
7. Approval to install `tzdata` (or to use the project's own virtual environment) if the owner wants the
   F2 counts measured before batch A. Nothing has been installed.
