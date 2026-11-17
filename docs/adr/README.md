# Architecture Decision Records

An ADR is written **only for a decision the owner has explicitly accepted**. Provisional or open
decisions (D1-D6 and every open question) stay in `docs/OPEN_QUESTIONS.md` and
`docs/ARCHITECTURE_PROPOSAL.md` section 11 until the owner reviews them.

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
