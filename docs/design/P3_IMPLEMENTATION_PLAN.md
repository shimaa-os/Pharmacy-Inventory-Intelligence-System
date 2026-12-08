# P3 implementation plan - Basic UI prototype

**Status: DRAFT - approved planning baseline. P3 has not started.** The owner's decisions of
2026-11-20 and 2026-11-21 are recorded in [ADR-0013](../adr/0013-p3-freshness-policy-and-data-source.md);
sections 2 and 3 summarize them. Measured results are labelled as such (section 7.1): they come from one
fixture profile and one seed and are not business rules. Items marked **proposal** are not approved.
Section 11 lists what still needs the owner's decision. Implementation starts only with the owner's
explicit approval of batch A. This document is not an ADR and changes no accepted ADR.

Related documents: [ADR-0013](../adr/0013-p3-freshness-policy-and-data-source.md),
[ADR-0005](../adr/0005-framework-independent-domain.md),
[ADR-0006](../adr/0006-fixed-technology-stack.md),
[ADR-0007](../adr/0007-p0-business-rules-and-scope.md),
[ADR-0008](../adr/0008-architecture-decisions-d1-d6.md),
[ADR-0011](../adr/0011-p2-synthetic-data-design-decisions.md),
[ADR-0012](../adr/0012-p2-implementation-decisions.md),
[ARCHITECTURE_PROPOSAL.md](../ARCHITECTURE_PROPOSAL.md) sections 5 and 8,
[IMPLEMENTATION_ROADMAP.md](../IMPLEMENTATION_ROADMAP.md).

Terms: **approved** = approved by the owner; **measured** = a result observed in a specific run, with its
limits; **proposal** = suggested here, not approved.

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
| G1 | F2 accepted: the default clean demo may show only fresh snapshots; P2 is not modified to create stale data. The defective dataset is selected explicitly to show stale and unknown. The Playwright smoke test uses the defective dataset and verifies all three states |
| G2 | The fixture profile's `reference_time` and demo `evaluation_time` are fixed constants in the settings. Consistency tests compare them with the actual P2 fixture output. P3 does not reproduce generator logic and does not calculate them at run time |
| G3 | The setting names of section 4.2 are approved. `INVENTORY_DATASET=defective` is allowed only when `FRESHNESS_MODE=demo`; `FRESHNESS_MODE=demo` is rejected when `DEBUG` is false |
| G4 | The tooling, endpoints, batches and disclaimer of sections 6, 7a and 8 are the approved planning baseline, subject to the per-batch review and approval gates and to explicit approval before any dependency is added or implementation starts |
| G5 | `invalid_as_of` is the issue code for a timezone-naive `as_of`. The module layout of section 3 is approved subject to inspecting the existing architecture. A `create_dev_user` management command reads its password from an environment variable and refuses to run when `DEBUG` is false |
| G6 | Login, logout and `me` are implemented in batch B. Batch A stays fully database-free. The owner's explicit approval is requested before batch B runs PostgreSQL or migrations |
| G7 | The unknown-state test strategy of section 4.3: pin the fixture profile and seed; verify that all three states are present; do not rely on unspecified random behavior; report explicitly if a future generator change removes the unknown case; P2 is not changed to add unknown rows |
| H1 | A missing freshness state makes the integration test fail, not skip; the message names the missing state, the pinned profile and seed, and the counts found for fresh, stale and unknown |
| H2 | An invalid or naive configured timestamp, or a manifest profile that differs from the configured profile, prevents start-up with a clear configuration error. Demo settings have no effect in normal mode. The API rejects client-supplied time or dataset parameters (H4); the server is the only authority. No silent fallback to another profile, dataset or time |
| H3 | No `mode`, `evaluation_time`, `reference_time` or `dataset` in the API responses in batch A. Tests verify the server configuration and fixture selection directly. Diagnostic metadata stays a possible future proposal with a concrete use case |
| H4 | A client-supplied `time` or `dataset` parameter is rejected with HTTP 400 Bad Request, not ignored. The server stays the only authority for the dataset and the evaluation time. Documented and tested |
| H5 | The snapshot `issue` field stays, as a nullable stable enum: `missing_as_of`, `invalid_as_of`, `future_as_of`, or `null` when there is no issue. No raw exceptions, filesystem paths or internal details. Documented in OpenAPI and tested for each applicable case |
| H6 | An unparsable or malformed `as_of` maps to `invalid_as_of`. `future_as_of` is kept for a valid timestamp that is in the future |
| H7 | The API rejects all of these query parameters with HTTP 400: `time`, `dataset`, `evaluation_time`, `reference_time` and `mode`. The server stays the only authority for these settings. Each parameter is documented and tested explicitly |
| H8 | Each read-only data endpoint explicitly allows its documented and supported query parameters, keeps rejecting the five of H7, and rejects any other unrecognized query parameter with HTTP 400 and a consistent error without internal details. Documented and tested: a valid supported parameter works, each H7 parameter is rejected, an arbitrary unknown parameter such as `foo` is rejected, a misspelled supported parameter is rejected. The complete allowed list of each endpoint is listed before implementation (section 6) |
| H9 | Allowed query parameters: `GET /api/v1/branches/` none; `GET /api/v1/products/` `page`, `page_size`, `search`; `GET /api/v1/inventory/snapshots/` `branch`, `page`, `page_size`. Everything else is rejected (H8) |
| H10 | `format` is rejected with HTTP 400 (the API is JSON-only). `page_size` is allowed with a default of 50 and a maximum of 200 (batch A review, 2026-12-06); a value of 0, a non-numeric value or a value above the maximum returns HTTP 400, never a silent clamp. `search` is limited to 100 characters; a longer value returns HTTP 400 and is never truncated. `branch` is required for the snapshots; a missing `branch` returns HTTP 400. An invalid value of a supported parameter returns HTTP 400 in the consistent error format, including a page beyond the available range |
| H11 | H8 stays scoped to the read-only data endpoints of batch A. The query-parameter policy of the authentication endpoints is defined and approved during batch B planning, before those endpoints are implemented |

The fixture is generated with `generate_synthetic_data --profile fixture --out synthetic_output/...`
(git-ignored). The generator produces files only and needs no database.

## 3. Architecture (decision 2) and module placement

```
backend/domain/freshness.py      the rule: assess_freshness, FreshnessIssue (stdlib only, ADR-0005)
backend/apps/inventory/          adapter, services and API; no model is added before P4
    repository.py                file repository adapter: the only code that reads the CSV files
    services.py                  joins rows, calls the domain, builds the response data
    api/                         serializers, views, urls (read-only)
```

The layering and the rules of decision 2 are approved. The module names are approved subject to inspecting
the existing architecture when batch A is reviewed (G5).

- The adapter returns plain typed rows (for example frozen dataclasses). The service and the views do not
  know that files exist, so a P4 database adapter replaces only `repository.py`.
- The adapter reads CSV output by path. It does not import `apps.datagen`. A static test (an AST check like
  the one in `tests/datagen/test_allowlist.py`) proves that nothing in `apps/inventory` imports the
  generator, and that the generator's only outside importer is still its management command.
- The domain stays pure: `assess_freshness(observation, now, policy)` takes `now` and the policy as
  arguments, reads no clock and no setting. The existing types (`StockObservation`, `FreshnessPolicy`,
  `FreshnessAssessment`, `FreshnessStatus`) are reused; `FreshnessAssessment` gets an optional issue
  field (clarification C), whose values are the three of H5 (`FreshnessIssue`, section 4.1). The
  "provisional" docstring is rewritten, and the tests that pin the types are updated in the same batch.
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

### 4.1 The rule (decisions 1, B, C, H5, H6)

| Input | Status | Issue |
|---|---|---|
| `as_of` missing or empty | `unknown` | `missing_as_of` |
| `as_of` timezone-naive | `unknown` | `invalid_as_of` |
| `as_of` unparsable or malformed | `unknown` | `invalid_as_of` (H6) |
| `as_of` a valid timestamp later than the evaluation time (zero tolerance) | `unknown` | `future_as_of` |
| `0 <= age <= max_age` (24 h by default setting) | `fresh` | none |
| `age > max_age` | `stale` | none |

`age = evaluation_time - as_of`; exactly 24 h is `fresh`. Only `fresh` counts as confirmed stock
(`DATABASE_DESIGN.md`). The issue is carried in the assessment and in the API response so the
validation problem is observable. The approved values are `missing_as_of` (H5), `invalid_as_of` (G5,
H6) and `future_as_of` (C); `issue` is `null` when there is none. By construction every `unknown`
snapshot has an issue, and every `fresh` or `stale` snapshot has `issue` null.

### 4.2 Two time values and how each is obtained (decisions 3, E, F1, F2, F3, G2, G3)

| | `reference_time` | `evaluation_time` |
|---|---|---|
| Meaning | a property of the dataset: the instant up to which the generator received data (ADR-0011) | the instant at which freshness is evaluated |
| Normal mode | not used for the evaluation | the server system clock, read once per request in the API layer |
| Demo mode | the fixed P3 constant for the fixture profile (F1, G2) | the fixed demo constant (F2, G2): the end of the business day of the fixture's `period_end` |
| Set by | server configuration only | server configuration or the clock only |

Settings (the names are approved, G3; all come from environment variables, decision E):

| Setting | Meaning | Default |
|---|---|---|
| `FRESHNESS_MODE` | `system` or `demo` | `system` |
| `FRESHNESS_MAX_AGE_HOURS` | the 24 h value of decision B | `24` |
| `INVENTORY_DATA_DIR` | the directory with the P2 output | none (required) |
| `INVENTORY_DATASET` | `clean` or `defective` (F3) | `clean` |
| `INVENTORY_FIXTURE_REFERENCE_TIME` | the fixture's `reference_time`, ISO 8601 UTC (F1) | `2026-05-05T21:00:00Z`, a fixed constant for the fixture profile |
| `FRESHNESS_DEMO_EVALUATION_TIME` | the demo `evaluation_time`, ISO 8601 UTC (F2) | `2026-04-30T21:00:00Z`, a fixed constant for the fixture profile |

The two constants were measured against the generator (section 7.1): they are exactly what the fixture
profile produces. They describe the fixture profile with seed 20260401 only.

How each value is obtained, exactly:

- **`reference_time`.** A fixed constant in the settings. It is not read from the manifest (the P2
  manifest has no `reference_time` and stays unchanged), and P3 does not calculate it (G2): the
  generator's rule (the end of the `Africa/Cairo` business day of `period_end` plus 5 days) stays in the
  generator. In P3 it is metadata about the dataset and the expected value of the consistency test.
- **Demo `evaluation_time`.** A fixed constant in the settings: the end of the business day of the
  fixture's `period_end`. It is also the `as_of` that every clean snapshot carries (measured).
- **Normal mode.** The clock is read in the API layer, never in the domain or the service; the service
  and the domain take the time as an argument.
- Neither value is calculated at run time, and no generator logic or generator import is copied into P3.

Start-up guards (approved, G3): `INVENTORY_DATASET=defective` is allowed only when
`FRESHNESS_MODE=demo`, and `FRESHNESS_MODE=demo` is rejected when `DEBUG` is false. So the defective data
and the demo time are never used by default or in a production configuration (F3). The frontend never
overrides either time (F2).

Start-up checks (approved, H2):

- An invalid or timezone-naive configured timestamp prevents start-up with a clear configuration error.
- The profile named in the dataset's `manifest.json` must match the configured profile; a mismatch
  prevents start-up.
- The demo settings have no effect in normal mode.
- The API rejects each of these query parameters with HTTP 400 Bad Request (H4, H7): `time`,
  `dataset`, `evaluation_time`, `reference_time` and `mode`. It does not ignore them. This applies to
  the query string of the read-only data requests. The 400 response uses the API's consistent error
  format, says that the parameter is not supported, and exposes no internal detail (the exact body is
  fixed in the batch A review). The server is the only authority for the evaluation time, the
  reference time, the dataset selection and the mode. Any other unrecognized query parameter is also
  rejected with HTTP 400 (H8); the allowed parameters of each endpoint are approved (H9) and listed in
  section 6.
- There is no silent fallback to another profile, dataset or time: a problem stops start-up.

No diagnostic metadata in the responses (H3): the API does not return `mode`, `evaluation_time`,
`reference_time` or `dataset`. The frontend needs `as_of` and `freshness`. The tests check the server
configuration and the fixture selection directly (for example by calling the settings loader and the
service), not through the public API.

Tests (decisions F1, F2, G2, G7, H1 to H8):

1. **Consistency (F1, G2).** A test generates the fixture profile with the generator (test code only,
   into a temporary directory) and compares the constants with its actual output: the
   `reference_time` constant equals the profile's `reference_time`, and the demo `evaluation_time`
   constant equals the `as_of` of the clean snapshots. Whether a test may import the generator must be
   checked against the isolation test of `tests/datagen/test_allowlist.py` in batch A.
2. **Deterministic rule.** Pure tests with a fixed `now` for exactly 24 h, just above 24 h, missing
   (`missing_as_of`), naive, unparsable and malformed (`invalid_as_of`), future (`future_as_of`) and
   very old (section 4.1).
3. **Three states without P2.** A service and API test on small CSV files written by the test itself
   proves that fresh, stale and unknown each come out of the adapter, the service and the API,
   independently of the generator.
4. **Pinned fixture (G1, G7, H1).** Section 4.3.
5. **Configuration (H2, H3, H4).** Tests of the settings loader and the service: each start-up check
   stops start-up with a clear error; demo settings have no effect in normal mode; the selected
   profile, dataset and time are the configured ones.
6. **Rejected parameters (H4, H7).** API tests, one explicit case for each of `time`, `dataset`,
   `evaluation_time`, `reference_time` and `mode`, on each read-only data endpoint: the request returns
   HTTP 400, the body shows no internal detail, and nothing in the server's settings or selection
   changes; the same request without the parameter still succeeds.
7. **The `issue` field (H5).** API tests on small CSV files written by the test: one snapshot for each
   case returns `missing_as_of`, `invalid_as_of` (naive, unparsable and malformed) and `future_as_of`,
   and `fresh` and `stale` snapshots return `null`; no value outside the enum and no path or exception
   text can appear in the field.
8. **Query parameter allow-list (H8, H9, H10).** API tests on each read-only data endpoint, against the
   allowed list of section 6:
   1. each allowed parameter works (including the pagination and search parameters);
   2. each of the five parameters of H7 is rejected with HTTP 400 (test 6);
   3. an arbitrary unknown parameter (for example `foo`) is rejected with HTTP 400;
   4. a misspelled supported parameter (for example `serach`, `pagee`, `brnach`) is rejected with
      HTTP 400;
   5. `format` is rejected with HTTP 400;
   6. the snapshots without `branch` return HTTP 400;
   7. an invalid value of a supported parameter (for example `page=abc`, `page=0` or `page_size=abc`)
      returns HTTP 400, and so does a page number beyond the available range;
   8. a parameter that an endpoint does not allow is rejected there even if another endpoint allows it
      (for example `page` on `branches/`).
   In every rejection the body is the consistent error format and shows no internal detail. A test
   also checks that the parameters documented in the OpenAPI schema are exactly the allowed ones.

### 4.3 The unknown-state test strategy (G7)

The defective fixture has only 2 unknown snapshots (section 7.1). The strategy keeps the test
deterministic and makes a change in P2 visible:

- The integration test and the Playwright smoke test pin the fixture profile, the seed (20260401), the
  `defective` dataset, the demo mode and the demo `evaluation_time` constant. The data is generated with
  the existing command and an explicit `--seed 20260401`. The P2 output for this profile and seed is
  already fixed by the golden manifest, so the test does not depend on unspecified random behavior.
- A precondition check runs first: the `manifest.json` of the dataset must name profile `fixture` and
  seed 20260401. A wrong dataset directory is then reported as such, not as a freshness problem.
- Then the test requires that `fresh`, `stale` and `unknown` each appear at least once. Exact counts are
  printed in the test output but not asserted, because they are measured results of this seed and not
  rules.
- If a state is missing, the test fails (H1); it does not skip and does not pass silently. Its failure
  message names the missing state, the pinned fixture profile and seed, and the counts found for fresh,
  stale and unknown.
- P2 is not changed to add unknown rows. If the unknown case disappears, the owner decides how to
  proceed; a change of the pinned seed or dataset needs approval.
- Test 3 above keeps proving the three states in P3's own code whatever P2 does.

## 5. Authentication (decision 4, G5, G6)

- Django session authentication with one development user, as D3 decided (httpOnly session cookie,
  CSRF). DRF already uses `SessionAuthentication` only and `IsAuthenticated` by default.
- Endpoints (the approved baseline, G4): `POST /api/v1/auth/login/`, `POST /api/v1/auth/logout/`,
  `GET /api/v1/auth/me/`, plus a way for the frontend to obtain the CSRF cookie. No registration, no
  password reset. They are implemented in batch B (G6).
- The development user is created by a `create_dev_user` management command (G5). It reads the password
  from an environment variable and refuses to run when `DEBUG` is false. There is no migration and no
  fixture with a fixed password. It needs a migrated database, so it belongs to batch B, and the owner's
  explicit approval is requested before batch B runs PostgreSQL or migrations (G6). The name of the
  password variable is a **proposal**.
- Batch A is fully database-free (G6).
- Roles, `Membership` and the chain scope are not built (P4). Until then the development user is tied to
  one fixture chain by a setting (**proposal**; Q3, one chain per user). Cross-origin handling between
  the Next.js dev server and Django (same-origin proxy or CORS) is a design point for batch B
  (**proposal**).

## 6. API (approved planning baseline, G4)

Under `/api/v1/`, read-only, JSON, with the generated OpenAPI schema and the consistent error format of
`ARCHITECTURE_PROPOSAL.md` section 5. Every response with stock numbers carries `as_of`, `freshness`
and `issue`.

| Endpoint | Purpose |
|---|---|
| `GET branches/` | branches of the user's chain |
| `GET products/` | products of the chain, paginated, searchable by name |
| `GET inventory/snapshots/?branch=<id>` | per product: `quantity`, `as_of`, `freshness`, `issue`; `branch` is required (H10) |

**The `issue` field (H5).** A nullable, stable enum. It is not diagnostic metadata: it describes one
snapshot's data problem.

| Value | Meaning |
|---|---|
| `missing_as_of` | the snapshot has no `as_of` |
| `invalid_as_of` | the `as_of` is timezone-naive, unparsable or malformed (H6) |
| `future_as_of` | the `as_of` is a valid timestamp later than the evaluation time |
| `null` | no issue (`fresh` and `stale` snapshots) |

The field never contains a raw exception, a filesystem path or any internal detail. It is documented
in the OpenAPI schema as a nullable enum with these values, and each applicable case is tested
(section 4.2, test 7).

**Rejected parameters (H4, H7).** These query parameters are rejected with HTTP 400 on the read-only data
endpoints, because the server alone decides these settings:

| Parameter | What only the server decides |
|---|---|
| `time` | the evaluation time |
| `evaluation_time` | the evaluation time |
| `reference_time` | the dataset's reference time |
| `dataset` | the dataset selection (clean or defective) |
| `mode` | the freshness mode (system or demo) |

Each is documented here and tested explicitly (section 4.2, test 6). The 400 response is declared in the
API description; the exact form is fixed in the batch A review.

**Allowed query parameters (H8, H9, H10).** Each endpoint explicitly allows the parameters below and
nothing else: any other name, including the five above, `format`, a misspelled one and an arbitrary one
such as `foo`, is rejected with HTTP 400. Names are case-sensitive, so `Page` is not `page`. The list is
approved (H9).

| Endpoint | Allowed query parameters | Notes |
|---|---|---|
| `GET branches/` | none | at most 30 branches per chain in the demo (Q9), so no pagination |
| `GET products/` | `page`, `page_size`, `search` | `search` filters by name and is limited to 100 characters; 2,000 products per chain in the demo, so the list is paginated |
| `GET inventory/snapshots/` | `branch`, `page`, `page_size` | `branch` is required (H10); one demo branch holds about 1,100 product pairs |

Not in the baseline, so not allowed: a freshness filter, sorting (`ordering`) and any filter other than
the ones above. Adding one later is a change of the contract.

Decided details (H10):

1. **`format`** is rejected with HTTP 400; the API is JSON-only. DRF consumes `?format=` itself during
   content negotiation and answers 404 for an unknown format, so reaching the 400 of H8 needs that
   override disabled (`URL_FORMAT_OVERRIDE`). This is how batch A reaches the decision; the decision is
   the 400.
2. **`page_size`** is allowed. DRF does not enable it by default, so batch A enables it. The default is
   **50** and the maximum is **200** (batch A review, 2026-12-06). `page=abc`, `page=0`,
   `page_size=0`, a non-numeric `page_size` and a `page_size` above the maximum all return HTTP 400.
3. **`branch`** is required on the snapshots. A request without it returns HTTP 400.
4. **Invalid values** of a supported parameter (for example `page=abc` or a page past the end) return
   HTTP 400 in the consistent error format. DRF's default for a page out of range is 404; batch A turns
   it into the 400 of this decision.
5. **`search`** is a case-insensitive substring match on the product name, limited to **100 characters**
   (batch A review, 2026-12-06). A longer value returns HTTP 400; it is never truncated and never
   silently ignored.

**Authentication endpoints (H11).** This policy covers the read-only data endpoints of batch A. The
query-parameter policy of the authentication endpoints is defined and approved during batch B planning,
before they are implemented.

Responses carry no diagnostic metadata (`mode`, `evaluation_time`, `reference_time`, `dataset`; H3). No
coverage, forecast, alert or alternative endpoint (P5 to P7). The default and the maximum `page_size`
(H10) and the exact fields are fixed when batch A is reviewed, before implementation.

## 7. Measured evidence and the owner's decisions on the findings

### 7.1 Measured evidence (results of one measurement; not decisions and not business rules)

These results are from the fixture profile with seed 20260401 only. They describe this dataset, they
change if the profile, the seed or the generator changes, and they were measured once, on one machine.

| Item | Result |
|---|---|
| Profile and seed | `fixture`, 20260401 |
| Period (inclusive) | 2026-04-01 to 2026-04-30 |
| Generator `reference_time` | `2026-05-05T21:00:00Z` (the end of the `Africa/Cairo` business day of 2026-04-30, plus 5 days) |
| Demo `evaluation_time` (end of the business day of `period_end`) | `2026-04-30T21:00:00Z` |
| Golden manifest | all 38 files matched, 0 mismatches |
| Measured on | 2026-11-21 |
| Environment | Windows; Python 3.14.10; the project environment created from the existing lock file with `python -m uv sync --frozen` in `backend/` (uv 0.13.8; 25 packages, including `tzdata` 2026.6 in the project environment only); `uv.lock` and `pyproject.toml` unchanged |
| Method | the fixture generated with the generator's public API (`fixture_profile()` and `generate_dataset`) into a new directory outside the repository; `inventory_snapshots.csv` of the clean dataset and of the `defective/` copy classified with the rule of section 4.1 and a 24 h limit; the measurement script is not committed |

Counts (152 snapshot rows in each dataset):

| Dataset | Evaluation time | fresh | stale | unknown |
|---|---|---|---|---|
| clean | demo `evaluation_time` (2026-04-30T21:00:00Z) | 152 | 0 | 0 |
| clean | `reference_time` (2026-05-05T21:00:00Z) | 0 | 152 | 0 |
| defective | demo `evaluation_time` (2026-04-30T21:00:00Z) | 97 | 53 | 2 |
| defective | `reference_time` (2026-05-05T21:00:00Z) | 0 | 150 | 2 |

What the data shows:

- **Clean.** All 152 snapshots have the same `as_of`, 2026-04-30T21:00:00Z: every branch reports through
  `period_end` and every report arrives before `reference_time`. The age is 0 h at the demo time and
  120 h at `reference_time`. With one threshold, no evaluation time can split them.
- **Defective.** There are 7 distinct `as_of` values:
  - 2026-04-30T21:00:00Z for 97 snapshots (fresh at the demo time);
  - 2026-04-06T22:00:00Z for 25 and 2026-04-10T22:00:00Z for 25: the two stopped branches
    (`branch-01-03` and `branch-02-03`), all of whose snapshots are stale;
  - 2026-03-07, 2026-03-09 and 2026-03-23 (21:00:00Z), one snapshot each, from the "very old `as_of`"
    defect, up to 1,296 h old;
  - an empty `as_of` for 2 snapshots (the "missing `as_of`" defect), which are `unknown`.
- Per branch at the demo time: `branch-01-01` 25 fresh, 1 stale, 1 unknown; `branch-01-02` 23 fresh,
  1 stale; `branch-01-03` 25 stale; `branch-02-01` 28 fresh, 1 stale, 1 unknown; `branch-02-02`
  21 fresh; `branch-02-03` 25 stale.
- Neither dataset has a future or a timezone-naive `as_of` (F4).
- Limits: one profile, one seed, one machine (Windows; not measured on Linux, where CI runs the golden
  test). The unknown state rests on 2 snapshots (1.3%).

### 7.2 The owner's decisions on the findings

- **F1.** The manifest has no `reference_time` and stays unchanged. P3 has a fixed constant (G2),
  verified by the consistency test (section 4.2).
- **F2 and G1.** The clean demo may show only fresh snapshots. P2 is not changed. Stale and unknown are
  demonstrated with the defective dataset, selected explicitly, and the Playwright smoke test verifies
  all three states on it. The condition of F2 (at least one fresh and one stale snapshot) is met on the
  measured data (97 fresh, 53 stale).
- **F3 and G3.** The dataset is selected by an explicit setting, default clean. The defective data is
  allowed only in demo mode, and demo mode is rejected when `DEBUG` is false.
- **F4.** Unit tests are sufficient for a future `as_of`.
- **F5.** The negative-quantity UI hint is deferred; the API passes quantities as they are in the data.
- **G7.** The unknown-state test strategy of section 4.3.

## 7a. Frontend tooling and process (approved planning baseline, G4)

The owner approved this table as the planning baseline on 2026-11-21. It stays subject to the per-batch
review and approval gates. Nothing is implemented before the owner approves batch A, and every new
dependency, tool and CI job needs the owner's explicit approval before it is added.

| Item | Baseline |
|---|---|
| Folder | `frontend/` |
| Runtime and package manager | Node LTS with npm; `package-lock.json` committed; exact versions pinned and checked when batch B starts |
| Framework | Next.js (App Router) + TypeScript |
| API types | `openapi-typescript` for types only, plus a small `fetch` wrapper; the OpenAPI schema file is committed and CI fails if schema or types drift from the backend |
| Styling | plain CSS Modules, no UI library |
| UI strings | one strings module, English only (Q10) |
| Tests | Vitest unit tests (added with the owner's approval in batch B) and a Playwright smoke test on the pinned defective fixture (section 4.3) that verifies the fresh, stale and unknown states |
| CI | a `frontend` job (typecheck, unit tests, build, drift check; no lint gate, because ESLint was deliberately not added in batch B) and a job that runs the smoke test against the running backend and frontend |
| Docker | a `web` service in Compose (`ARCHITECTURE_PROPOSAL.md` section 10) and the `Africa/Cairo` check on the API image |
| Disclaimer | one component in the shared layout footer, shown on every page |

## 8. Batches (approved planning baseline, G4, G6) and gates

Gates for every PR, as in P2: implement (unstaged), independent read-only review, commit, push and PR,
CI check, merge. Each step needs the owner's explicit go-ahead.

| Batch | Content | Database |
|---|---|---|
| A - backend read API | `assess_freshness` and its tests (the types and the pinned tests change); the file repository adapter; services; read-only endpoints for branches, products and snapshots; settings and start-up guards; the OpenAPI schema; the no-generator-import test; the consistency tests | **none: fully database-free** (G6) |
| B - frontend skeleton and login | `frontend/`, type generation, the strings module, login, logout and `me`, the CSRF handling, the `create_dev_user` command | needs PostgreSQL and `migrate` (the existing migrations only) for the development user: **the owner's explicit approval is requested before it runs** (G6) |
| C - views | branch and product list, stock view with freshness badges, empty and error states, the disclaimer | none |
| D - tests, CI, Docker | Playwright smoke test on the pinned defective fixture, CI jobs, the Compose `web` service, the `Africa/Cairo` check, the README section | the smoke test needs the database (approval at that time) |

## 9. Acceptance criteria for P3

From the roadmap and ADR-0013:

1. Stale and unknown data are visibly distinguished from fresh. In the demo this is shown with the
   defective dataset, selected explicitly (G1).
2. No business logic in the UI: the badge is rendered from the `freshness` field; the frontend contains no
   threshold, no time arithmetic and no way to send an evaluation time.
3. The freshness rule matches section 4.1 in unit tests: 24 h exactly, just above 24 h, missing
   (`missing_as_of`), naive, unparsable or malformed (`invalid_as_of`), future (`future_as_of`) and a
   very old value; all pure and database-free.
4. The evaluation time follows section 4.2 and is deterministic in tests; the frontend cannot override
   either time, and a client-supplied `time`, `dataset`, `evaluation_time`, `reference_time` or `mode`
   parameter is rejected with HTTP 400 (H2, H4, H7).
5. Nothing under `apps/inventory` imports the generator, and the generator is still imported only by its
   command (static test).
6. No product or inventory model and no migration other than those the P1 skeleton already has.
7. A Playwright smoke test passes on the pinned defective fixture: login, branch and product list, stock
   view with the fresh, stale and unknown badges verified, an empty state and an error state.
8. The OpenAPI schema generates without warnings (the existing test) and the generated types match it.
9. `Africa/Cairo` is verified in the Docker image (ADR-0012), as an environment/runtime item.
10. All existing tests and CI jobs still pass; the P2 golden files, the P2 manifest and the generator are
    unchanged.
11. The consistency test passes: the fixed constants match the actual P2 fixture output (F1, G2).
12. The pinned fixture test (section 4.3) finds fresh, stale and unknown on the defective dataset. If a
    state is missing, it fails with a message that names the missing state, the pinned profile and seed,
    and the counts found (H1); P2 is not changed (F2, G7). Measured on 2026-11-21: 97 fresh, 53 stale,
    2 unknown (section 7.1).
13. The default dataset is clean, and the defective dataset cannot be selected by default or when demo
    mode is not allowed (F3, G3).
14. Batch A needs no database (G6).
15. Each start-up check of H2 prevents start-up with a clear configuration error, demo settings have no
    effect in normal mode, and there is no silent fallback to another profile, dataset or time.
16. The API responses contain no `mode`, `evaluation_time`, `reference_time` or `dataset` (H3).
17. A request with any of `time`, `dataset`, `evaluation_time`, `reference_time` or `mode` returns
    HTTP 400 with no internal detail, and each parameter is documented and tested explicitly (H4, H7).
18. The snapshot `issue` is a nullable enum (`missing_as_of`, `invalid_as_of`, `future_as_of`, `null`)
    documented in the OpenAPI schema, with a test for each applicable case, and it never exposes a raw
    exception, a filesystem path or an internal detail (H5).
19. Each read-only data endpoint has the explicit allow-list of section 6 (H9). On each endpoint these
    are tested (test 8): a valid supported parameter works; each H7 parameter is rejected; an arbitrary
    unknown parameter is rejected; a misspelled supported parameter is rejected; `format` is rejected;
    the snapshots without `branch` return HTTP 400; an invalid value of a supported parameter and a page
    beyond the available range return HTTP 400. Every rejection is HTTP 400 with the consistent error
    format and no internal detail. The parameters in the OpenAPI schema are exactly the allowed ones.

## 10. Risks

- **The default (clean) demo shows only fresh stock (F2, G1).** Every clean snapshot has the same
  `as_of`. Mitigation: the defective dataset is selected explicitly for the stale and unknown cases, and
  the smoke test uses it.
- **The unknown state rests on 2 snapshots (G7).** A change in P2 could remove it. Mitigation: the
  pinned fixture test reports it explicitly, and the crafted-CSV test keeps proving the state in P3's
  own code.
- **A valid parameter rejected by mistake (H8).** The allow-list could miss a parameter that the UI or
  DRF needs (pagination, search). Mitigation: the list of section 6 is approved (H9), test 8 covers
  every allowed parameter, and the schema and the allow-list are checked against each other.
- **The nullable enum in the OpenAPI schema (H5).** The existing schema test fails on any warning, and a
  nullable enum can raise an enum-naming warning. Mitigation: the schema test must stay green in batch
  A, and the generated types are checked for drift.
- **Contract drift at P4.** Mitigation: the adapter boundary, the response shapes fixed in batch A, and
  the committed schema with a drift check.
- **Cookie and CSRF handling between two origins** is the part most likely to cause rework. Mitigation:
  tested in batch B with the real session flow.
- **Scope creep** into P5 (coverage, forecasts). Mitigation: the endpoint list in section 6 and the
  out-of-scope list in section 1.
- **Dependencies.** Node, Next.js, Playwright and the type generator are new; each needs approval.

## 11. Remaining items that need the owner's decision

The questions of the earlier drafts and H1 to H11 are decided: the report of a missing state, the start-up
checks, the response metadata, the rejection of client parameters and of unknown query parameters, the
`issue` field, the mapping of malformed values, the allowed query parameters and their details, and the
scope of H8. What remains:

1. **Start of batch A.** Batch A starts only with the owner's explicit go-ahead. Every dependency, tool
   and CI job needs approval before it is added (G4).
2. **The development user details** (batch B): the name of the password variable, the link to one
   fixture chain by a setting, and the cross-origin handling between Next.js and Django.
3. **The query-parameter policy of the authentication endpoints** (H11): defined and approved during
   batch B planning, before those endpoints are implemented.
4. **Before batch B:** the explicit approval to run PostgreSQL and `migrate` (G6). This is a gate, not an
   open design question.

The `page_size` default (50) and maximum (200) were decided in the batch A review on 2026-12-06 and are
recorded in ADR-0013 (H10); they are no longer an open item.

Diagnostic metadata in the responses is not an open item: it is not approved (H3) and stays a possible
future proposal, to be made with a concrete use case.
