# ADR-0013: P3 freshness policy (Q22), fixture data source, evaluation time and development login

## Status
Accepted - 2026-11-20, owner approval of decisions 1 to 4 and clarifications A to E below, given during
the P3 planning review, and of clarifications F1 to F5, given in the review of the first P3 plan draft. ADR-0007 is not edited: this ADR resolves Q22 (the freshness gap that Q5 left
open) and adds the P3 decisions. Everything under "Not decided" is **not** an owner decision.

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

### Not decided (open; proposals live in the P3 plan)
- The frontend tooling (folder, package manager, type generation, styling, test and CI jobs, the
  Compose `web` service), the placement of the disclaimer, the endpoint list and the batch process.
- The names of the settings, and the exact way the two default values are supplied (see the plan,
  section 4.2).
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

## Consequences
- The 24-72h range is `stale`, so the 72-hour threshold has no effect in P3.
- P5 reuses the P3 freshness function instead of implementing it.
- P3 adds an adapter that P4 replaces; the frontend-facing response shapes are the stable part.
- Q22 is closed by this ADR. The Q5 per-chain configuration stays a P4 matter.
- By the generator code, every snapshot of the clean dataset has the same `as_of` (the end of
  `period_end`), so the clean dataset alone cannot show both fresh and stale stock at any single
  evaluation time. The fresh, stale and unknown distinction needs the defective dataset (F3) or test
  data. The plan, section 7, records this and how it is checked.
