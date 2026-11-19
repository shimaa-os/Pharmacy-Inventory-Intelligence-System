# ADR-0009: Branch reporting day (data model for Q23)

## Status
Accepted - 2026-11-19, owner approval of design A and of decisions 1-8 below (the timezone value,
the quality-flag placement and the P2 representation were settled in the owner's reviews the same
day). The items under "Still OPEN or deferred" are not decided.

## Context
ADR-0007 decided Q23: a day with no sales record for a product is zero if the branch reported data
that day, and unknown (excluded from averages) if it did not. The schema had no record of whether a
branch reported a day. Sales are ledger rows, `inventory_snapshot` keeps only the latest state per
branch and product, and `as_of` measures stock freshness. An empty list of sales could not be told
apart from a missing report.

## Decision

### Approved
1. **Entity.** Add a dedicated entity `branch_reporting_day`: one record per branch per business
   date, with `UNIQUE(branch_id, business_date)`. A `chain_id`, if included, must equal the
   branch's chain.
2. **Definition.** A report means the branch submitted its sales data for that specific business
   date. An inventory snapshot alone is not a sales report.
3. **Granularity.** Branch level in the MVP. A date is complete or missing for the branch as a
   whole; partial per-product reporting is out of scope.
4. **Sales without a reporting record.** A data-quality inconsistency: flag it and exclude that day
   from demand-average calculations. The sales transactions are kept and never deleted because of
   it.
5. **Late reports and corrections.** Late reports are accepted. `first_received_at` and
   `last_received_at` are kept and `submission_count` is maintained, so that what was known as of a
   given timestamp can be evaluated where applicable.
6. **Timezone.** One fixed timezone for the prototype, `Africa/Cairo`; no per-chain or per-branch
   timezone setting.
7. **Quality flag placement.** The data-quality flag for a sale without a reporting record is
   **not** stored on `inventory_snapshot`, because the problem concerns sales and reporting, not
   stock. Its design must link the issue to the reporting day or to the ingestion operation.
8. **Representation in the P2 output.** Sales without a reporting record is an explicit defect type
   supported by the P2 defect injector. In the P2 output it appears as a Data Quality Issue tied to
   `branch_id` and `business_date`, without assuming that a reporting record exists for that date.
   It has a configured injection rate and a test that verifies it is detected. This is the
   representation in the P2 output only; it is not a decision about the schema or permanent storage.

The three cases for a branch, product and date:

- reported, no sales: the record exists and there are no sales, so demand is **zero**;
- reported, with sales: the record exists, so demand is the net sales;
- not reported: no record, so demand is **unknown** and the day is excluded from averages.

### Still OPEN or deferred
- **Q8 (P5):** how the 28-day window counts days (calendar days or reported days), and the minimum
  number of reported days needed for confidence.
- **Permanent storage of data-quality defects (P4):** where the defects tied to transactions or to
  reporting are stored, including the flag in decision 7. That design is not done yet and is part of
  the P4 database design.
- **Field names and `source` values:** suggestions until the P4 database design is approved. The
  suggested fields are `id`, `branch_id`, `business_date`, `first_received_at`, `last_received_at`,
  `submission_count`, `source` (subject to the conventions in `docs/DATABASE_DESIGN.md`).

## Alternatives
Considered in the design investigation and not chosen: inferring reporting from existing snapshots
or transactions, extending an existing table, and one sales row per branch, product and day.

## Consequences
- P2: the generator produces reporting days, keeps a reported zero-sales day, a missing day and a
  sale without a report distinguishable, and includes sales without a reporting record as an
  explicit defect type (decision 8).
- P4: a new table with the unique constraint, the design of where data-quality defects are stored,
  and a seed loader that loads a branch before its reporting days.
- P5: demand averages use reported days only. `DemandHistory` will need a way to tell reported days
  apart from missing ones; its shape is not decided here and no code is changed by this ADR.
- Implementation note: `Africa/Cairo` observes daylight-saving time, so `business_date` and the
  daily aggregation must use timezone-aware date boundaries, not a fixed 24-hour day.
- P7: the stopped-reporting alert is derived from these records.
- Q8 is only partly decided until the open part is answered. ADR-0007 is not edited; it records the
  decisions of the P0 session.
