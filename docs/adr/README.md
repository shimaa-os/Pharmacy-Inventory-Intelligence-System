# Architecture Decision Records

An ADR is written **only for a decision the owner has explicitly accepted**. Provisional or open
decisions (currently parts of Q6, Q7, Q8 and Q16 — Q16 parts 2 and 3; Q21 is deferred to P9; Q22 was
decided in ADR-0013; Q19 and Q20 were decided in ADR-0016) stay in `docs/OPEN_QUESTIONS.md` until the
owner reviews them.

Format of every ADR: **Status, Context, Decision, Alternatives, Consequences.**
The Status section names the date and the source of the approval.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-user-identity-without-tenant-fields.md) | `User` is a global identity with no tenant fields (Q17) | Accepted |
| [0002](0002-email-system-wide-case-insensitive-uniqueness.md) | Email unique system-wide, case-insensitive, enforced in the DB (Q18) | Accepted |
| [0003](0003-prototype-email-charset-printable-ascii.md) | Prototype email charset: printable ASCII only (Q21) | Accepted (prototype only) |
| [0004](0004-custom-user-model-bigint-id.md) | Custom `User` model before the first migration, `bigint` id | Accepted |
| [0005](0005-framework-independent-domain.md) | Framework-independent domain package | Accepted |
| [0006](0006-fixed-technology-stack.md) | Fixed technology stack | Accepted |
| [0007](0007-p0-business-rules-and-scope.md) | P0 business rules and scope (Q1-Q16, Q23, Q24) | Accepted |
| [0008](0008-architecture-decisions-d1-d6.md) | Architecture decisions D1-D6 | Accepted |
| [0009](0009-branch-reporting-day.md) | Branch reporting day: how Q23 is recorded | Accepted |
| [0010](0010-dataset-size-vs-supported-scale.md) | P2 dataset size (Q9) versus supported system scale (NFR-08) | Accepted |
| [0011](0011-p2-synthetic-data-design-decisions.md) | P2 synthetic data design: returns, stock simulation, assortment, time | Accepted |
| [0012](0012-p2-implementation-decisions.md) | P2 implementation decisions (batches B to D, closing review) | Accepted |
| [0013](0013-p3-freshness-policy-and-data-source.md) | P3 freshness policy (Q22), fixture data source, evaluation time and development login | Accepted |
| [0014](0014-permission-matrix-and-membership-rules.md) | Permission matrix and membership rules; FR-17 assigned to a dedicated `audit` app | Accepted |
| [0015](0015-data-protection-audit-and-logging.md) | Data protection, audit content and logging (Q16 part 1) | Accepted |
| [0016](0016-database-environments-roles-and-tenant-context.md) | Database environments, roles and tenant context (Q19, Q20) | Accepted |
| [0017](0017-p4-schema-shape-and-deferrals.md) | P4 schema shape and deferrals | Accepted |
