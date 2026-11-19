# ADR-0010: P2 dataset size versus supported system scale (Q9, NFR-08)

## Status
Accepted - 2026-11-19, owner decision after the NFR-08 / Q9 investigation. ADR-0007 is not edited:
this ADR clarifies Q9 without reopening it and separates it from NFR-08. The items under "Still
OPEN or deferred" are not decided.

## Context
NFR-08 in `docs/PROJECT_DISCOVERY.md` read "dashboards responsive for ~10² branches / ~10⁴ products
[ASSUMPTION, Q9]", so it pointed to Q9 for confirmation. Q9 (ADR-0007) decided the synthetic data:
3 chains, 10-30 branches each, about 2,000 products, 6 months of daily transactions, a small seeded
fixture for tests and a full demo set. The two describe different things: the size of the data that
P2 generates, and the scale the system must support. Q9 also did not say whether "about 2,000
products" is per chain or in total, although products are per chain (Q4).

## Decision

### Approved
1. **Separation.** Q9 defines the synthetic dataset size for P2. NFR-08 defines the supported
   system scale, which is independent of the size of the demo data.
2. **Q9 clarified, not reopened.** 3 chains; 10-30 branches per chain; about 2,000 products per
   chain (about 6,000 in total); 6 months of daily transactions; a small seeded fixture for tests
   and a full demo set.
3. **NFR-08.** The figures ~10² branches and ~10⁴ products stay an independent assumption that is
   not confirmed; Q9 is not the source that confirms them. A measurable response-time target is
   deferred to P8. P8 uses a separate scale profile for performance testing.
4. **P2 generator.** Parameterized, with no hard-coded dataset sizes. Streaming output.
   Reproducible: the same seed and the same configuration produce the same data. It accepts a
   configurable scale profile for NFR-08 but does not generate it by default. The full parameters of
   that profile (chains, history length, products per chain or in total) are set when the NFR-08
   figures are confirmed (P8). Parameterization and streaming can be tested at a small size without
   generating the full scale profile.

### Still OPEN or deferred
- **P2 design: product distribution over branches.** It is not assumed that every branch sells
  every product of its chain.
- **P2 design: transaction granularity.** Daily aggregated records or individual transactions.
- **NFR-08 figures and target.** The figures stay an unconfirmed assumption (including whether
  ~10⁴ products is per chain or in total); the response-time target is set in P8.

## Alternatives
Using the NFR-08 figures as the P2 dataset size from the start, and choosing a third, intermediate
size. Neither was chosen.

## Consequences
- P2: size profiles are a small seeded test fixture, the full demo set (Q9) and a configurable
  NFR-08 scale profile, which the generator accepts but does not generate by default; its full
  parameters are set in P8.
- P8: the performance check uses the NFR-08 scale profile, and the response-time target for NFR-08
  is defined there.
- The size estimates made during the investigation depend on the two open P2 design points and
  were not measured; they are not recorded as decisions.
- No code is changed by this ADR, and P2 has not started.
