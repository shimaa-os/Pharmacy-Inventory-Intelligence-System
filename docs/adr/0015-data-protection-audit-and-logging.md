# ADR-0015: Data protection, audit content and logging (Q16 part 1)

## Status
Accepted - 2026-12-10, owner decision. Closes Q16 part 1 and the P4 start gate it represented
(`docs/OPEN_QUESTIONS.md`; P4 in `docs/IMPLEMENTATION_ROADMAP.md`). It does not decide Q16 parts 2
and 3.

## Context
The following are facts verified on 2026-12-10 and are **not legal advice**:
- Egypt's Personal Data Protection Law No. 151 of 2020, with its Executive Regulations (Ministerial
  Decree No. 816 of 2025), became fully enforceable on 1 November 2026.
- Controllers and processors need a licence or permit from the Personal Data Protection Centre
  (PDPC).
- Transferring personal data outside Egypt needs a separate PDPC licence or permit.
- Health data is sensitive personal data.

The prototype uses synthetic data only, but the project may later be used by a real pharmacy, so it
is designed real-ready. Q16 part 1 asked which regulatory and data-protection constraints apply to
user accounts, the audit trail (FR-17) and logging. This ADR records the owner's decision; it is not
a legal opinion and does not replace the review required before any real data is used.

## Decision

### a. Stance: real-ready by design, synthetic-only until review
No real personal data enters any environment (dev, CI, staging, production) until a legal review
confirms the PDPC licensing position. Until then all data is synthetic (P2 generator) and development
credentials are throwaway.

### b. Data minimization
The only personal data the system stores is staff account data: `email` and `full_name` on `User`.
Patient data, prescriptions and any health data about individuals are an explicit non-goal; adding
any of them requires a new ADR and a fresh legal review.

P4 acceptance tests:
- a test fails if a model field outside the allow-list stores personal data (allow-list:
  `User.email`, `User.full_name`);
- no patient, prescription or individual health model or field exists; adding one fails the
  allow-list test.

### c. Audit content
Audit rows identify people only by user id (`actor_id` and ids inside diffs). No email, full name or
other personal data inside audit diffs. Membership changes are recorded with user ids.

P4 acceptance tests:
- audit diffs for membership and threshold changes contain no email or full name;
- audit diffs refer to people only by user id (`actor_id` or an id inside the diff);
- an audited membership change stores the affected user id, not the email or full name.

### d. Logging
Application logs never contain emails, full names, passwords, session ids, CSRF tokens or request
bodies of authentication endpoints. People are referenced by user id only. Failed logins are logged
without the submitted email.

P4 acceptance tests:
- log capture during login success, login failure and membership changes contains no email,
  password, session id or CSRF token;
- a failed login is logged without the submitted email, and the request body of the authentication
  endpoint is not logged;
- log records reference people by user id only.

### e. Deletion and erasure
ADR-0014 keeps "users are deactivated, never deleted". An erasure request is served by anonymization:
email and full_name are replaced with non-identifying values, the user is deactivated, and the user id
and audit rows remain. Because of (c), audit rows contain no personal data to erase.

P4 acceptance tests:
- anonymizing a user replaces email and full_name, deactivates the user, keeps the user id and leaves
  audit rows unchanged and still resolvable;
- an erasure request never hard-deletes the user or the audit rows;
- the anonymized values are non-identifying and do not collide with a real account's unique email.

### f. Retention
Retention periods are configuration settings, not hard-coded. Assumed defaults, to be confirmed by
the legal review: application logs **90 days** (**ASSUMPTION**); audit rows kept while the chain is
active (**ASSUMPTION**).

P4 acceptance tests:
- retention values are read from settings and have the documented defaults;
- changing a retention setting changes the effective period without a code change.

### g. Hosting
Any deployment that stores real personal data outside Egypt requires the PDPC cross-border permit.
Recorded as an **OPEN** pre-go-live risk; it does not block P4, which runs on local and CI PostgreSQL
only.

## Alternatives
- **Store emails in audit diffs.** Rejected: it creates an erasure conflict, because audit rows are
  append-only and would then hold personal data that cannot be erased.
- **Hard-delete users.** Rejected by ADR-0014: it would break the audit trail and reviewer references.
- **Defer Q16 to go-live.** Rejected: the schema would bake personal data into audit diffs and logs,
  and the erasure and retention rules would arrive too late.

## Consequences
- P4 implements (c) audit content, (d) logging, (e) erasure by anonymization and (f) retention
  settings; their acceptance tests are listed above.
- (g) cross-border hosting stays OPEN until deployment planning; it does not block P4.
- The legal review confirming the PDPC licensing position is a precondition for any real data in any
  environment.
- Q16 part 1 is closed. Q16 parts 2 and 3 stay OPEN.
- P4 follow-up (2026-12-11, cross-reference only): the type and validation of `AUDIT_RETENTION`, and
  the anonymized-email collision rule, are concretized in
  [ADR-0017](0017-p4-schema-shape-and-deferrals.md) decision h. The data-protection decisions above
  are unchanged.
