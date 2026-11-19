# ADR-0007: P0 business rules and scope (Q1-Q16, Q23, Q24)

## Status
Accepted - 2026-11-19, owner answers in the P0 decision session. For every question below the owner
chose the recommended option. Q22 (the 24-72h freshness gap) is **not** covered and stays OPEN.

## Context
Q1-Q16 in `docs/OPEN_QUESTIONS.md` held working defaults that were never reviewed, so P0 (requirements
and scope validation) could not be closed. Q23 and Q24 were raised during P1 review and block the
synthetic data generator (P2) and the coverage logic (P5).

## Decision
Scope and audience
- Q1: the prototype is an **internal demo** (correctness and clarity over visual polish).
- Q10: **English only** first; all UI strings are kept in separate files so Arabic can be added later.
- Q11: the roadmap order is kept: **UI prototype (P3) before database and multi-tenancy (P4)**, on a
  stable API contract.
- Q14: reorder **suggestions only** (no draft purchase requests). Q15: **no** inter-branch transfer
  suggestions in the MVP. Q16: no regulatory constraints for synthetic data; a disclaimer "decision
  support, not clinical advice" is added.

Users and data
- Q2: roles are Chain Admin, Purchasing Manager, Branch Manager, Pharmacist, Analyst; **only the
  Pharmacist role approves or rejects a medication alternative**.
- Q3: a user belongs to **one chain**.
- Q4: **per-chain products**, with a **global active-ingredient reference** table.
- Q9: synthetic data in two sizes: a **small seeded fixture for tests** and a **full demo set**
  (3 chains, 10-30 branches each, about 2,000 products, 6 months of daily transactions).
- Q13: one sellable unit per product; no strip/box conversion.
- Q24: stock and sales quantities are **whole sellable units (integers)**. Pack sizes and fractional
  quantities are deferred to P9.
- Q23: a day with no sales record for a product is **zero** if the branch reported data that day, and
  **unknown** (excluded from averages) if the branch reported nothing that day.

Rules
- Q5: **24h fresh, >72h stale** (configurable); no `as_of` means **unknown**. The status between 24h and 72h is Q22
  and is still OPEN.
- Q6: an alternative must have the **same active-ingredient set, strength, dosage form and route**;
  everything else is excluded.
- Q7: risk levels by days of cover: **watch < 14, at_risk < 7, critical < 3**; reorder **target 30 days** (configurable).
- Q8: the forecast baseline is a **28-day moving average** without seasonality.
- Q12: the demand signal is **sales net of returns**; transfers are ignored.

## Alternatives
Each question offered the alternatives listed in `docs/OPEN_QUESTIONS.md` and in the P0 session, for
example investor demo or real-chain pilot (Q1), a shared global catalog (Q4), a single 24h threshold (Q5),
form differences allowed in alternatives (Q6), decimal or pack-based quantities (Q24), and treating every
missing day as zero or as unknown (Q23). They were not chosen.

## Consequences
- Domain types keep `int` for quantities (the earlier placeholder is now the chosen type for the MVP).
- Q5 is only partly decided until Q22 is answered.
- Open questions that remain: Q19, Q20 and Q22. Q21 stays deferred to P9.
