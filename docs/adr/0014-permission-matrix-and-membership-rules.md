# ADR-0014: Permission matrix and membership rules

## Status
Accepted - 2026-12-10, owner decision. Amended 2026-12-10 - owner-approved corrections to the
authorization model, audit immutability, break-glass and Django admin scope; the amendment markers
are in decisions 1, 3, 4 and 5. This ADR supersedes the "assumption" status of the
permission matrix in `docs/PROJECT_DISCOVERY.md` section 3. The five tenant roles themselves are not
changed: Q2 (ADR-0007) already decided them, and Q3 (one chain per user, ADR-0007) is unchanged.
FR-17 was unassigned until now; decision 4 below assigns it.

## Context
`PROJECT_DISCOVERY.md` section 3 lists the five tenant roles and a "Can do" column that the owner
recorded as an assumption on 2026-11-20, to stay an assumption until P4. The P1 sign-off
(`ARCHITECTURE_PROPOSAL.md`, `IMPLEMENTATION_ROADMAP.md`) repeats that status, and
`ARCHITECTURE_PROPOSAL.md` section 12 leaves FR-17 "not assigned yet (to decide in P4)".

P4 acceptance requires that "each role's allowed/denied actions tested" and that a cross-tenant
leakage suite passes for every endpoint. Neither can be written against an assumption: the tests
would encode an unapproved policy. P4 therefore starts by fixing the matrix and the membership
shape, which is what this ADR does. It records rules only; no code is added here.

## Decision

### 1. Membership uniqueness and multiple roles
`Membership` is unique on `(user, chain, branch, role)` with `nulls_distinct=False`, so one user may
hold several roles in the same branch (for example a branch manager who is also the pharmacist).
One active chain per user (Q3, ADR-0007) is unchanged.

Authorization is evaluated per membership as a `(role, scope)` pair. An action on a branch is allowed
only if a single active membership grants that action on that branch (or chain-wide, for chain-level
roles). Permissions and scopes from different memberships are never combined.

Re-adding a role that already exists as an inactive membership reactivates that row; it never creates
a duplicate.

P4 acceptance tests:
- the database rejects a duplicate `(user, chain, branch, role)` row, including when `branch` is null;
- two rows that differ only by `role` are accepted, and each grants only its own `(role, scope)`
  permissions;
- a user who is `branch_manager` of branch A and `pharmacist` of branch B can approve alternatives
  only in B, and cannot approve in A;
- re-adding a role that exists as an inactive membership reactivates the row and does not create a
  duplicate;
- a second active membership in another chain is rejected by the service-level MVP rule of Q3.

### 2. Branch scope of each role
`branch_manager` and `pharmacist` memberships require a non-null `branch`. `chain_admin`,
`purchasing_manager` and `analyst` memberships require a null `branch`.

P4 acceptance tests:
- a `branch_manager` or `pharmacist` membership with a null branch is rejected;
- a `chain_admin`, `purchasing_manager` or `analyst` membership with a non-null branch is rejected;
- a membership whose `branch` belongs to another chain is rejected.

### 3. Permission matrix
| Action | chain_admin | purchasing_manager | analyst | branch_manager | pharmacist |
|---|---|---|---|---|---|
| View stock / forecasts | all branches of the chain | all branches of the chain | all branches of the chain | own branch | own branch |
| Record / adjust stock | no | no | no | own branch | own branch |
| Replenishment suggestions | view | view and act | view | view own branch | none |
| Approve / reject alternatives | no | no | no | no | own branch only (Q2) |
| Configure thresholds | yes, audited | yes, audited | no | no | no |
| Manage branches | yes | no | no | no | no |
| Manage users and memberships | yes | no | no | no | no |
| View audit log and other users' emails | yes | no | no | no | no |

Additional rules:
- Nobody may create, change or deactivate their own memberships.
- The last active `chain_admin` of a chain cannot be deactivated or demoted.
- Break-glass: the platform admin may replace the `chain_admin` of a chain only when no active
  `chain_admin` can act, and the action is audited with the platform admin as actor.
- Platform admin is a Django staff flag, not a tenant role: it creates chains and the first
  `chain_admin` only, has no access to chain data, and the staff flag never bypasses tenant
  resolution.
- Users are deactivated, never deleted, to keep the audit trail intact.

P4 acceptance tests:
- for every endpoint in the matrix, an allowed and a denied request per role, with the expected
  status and no data leak in the denied response;
- branch scope: a `branch_manager` or `pharmacist` of branch A cannot read or write branch B, even
  within the same chain, and cannot read another chain's branch;
- replenishment suggestions: `purchasing_manager` can act, `chain_admin` and `analyst` can only view,
  `branch_manager` sees only own branch, `pharmacist` is denied;
- alternatives: only `pharmacist` approves or rejects, and only for own branch;
- thresholds and stock changes leave an audit row (see decision 4);
- a user cannot create, change or deactivate their own membership;
- deactivating or demoting the last active `chain_admin` is rejected;
- break-glass replaces a `chain_admin` only when no active `chain_admin` can act, is refused
  otherwise, and writes an audit row with the platform admin as actor;
- a staff user with no membership receives no tenant data, and adding the staff flag to a member does
  not widen that member's tenant scope;
- a deactivated user cannot authenticate, and the audit rows that name the user survive;
- only `chain_admin` can read the audit log and other users' email addresses;
- a user record is never deleted by any endpoint or management command in scope.

### 4. FR-17: a dedicated `audit` app
FR-17 is assigned to a dedicated `audit` app. Audited actions at minimum: membership
create/change/deactivate, alternative approve/reject, threshold changes, and stock
records/adjustments.

Audit rows are append-only. No endpoint, admin action or management command updates or deletes them;
the application database role has no `UPDATE` or `DELETE` privilege on the audit table (P4 implements
this with the role split decided for RLS). Audit retention and personal data in audit diffs are
governed by [ADR-0015](0015-data-protection-audit-and-logging.md) (Q16 part 1).

P4 acceptance tests:
- each listed action writes exactly one audit row with actor, action, object type and object id,
  timestamp, and the before/after difference;
- a read action writes no audit row;
- the audit row is written in the same transaction as the action it records, so a failed action
  leaves no audit row and a successful one cannot silently omit it;
- an update and a delete attempt are rejected at the API layer;
- an update and a delete attempt are rejected at the database layer for the application role.

### 5. Django admin risk
Risk noted: Django admin must not expose tenant data. P4 decides how — restricted registration, or
admin disabled outside `DEBUG`.

P4 acceptance tests:
- no staff user, including the platform admin, can list or open tenant data in the admin; the only
  admin-reachable objects are chains and the bootstrap of the first `chain_admin`;
- the chosen option (restricted registration or disabled outside `DEBUG`) is asserted by a test, not
  only documented;
- the admin path is covered by the cross-tenant leakage suite.

## Alternatives
- **Unique `(user, chain, branch)` with one role per membership.** Not chosen: it would forbid a
  branch manager who is also the pharmacist, or force a separate role table.
- **Multiple chains per user (relaxing Q3).** Not chosen: Q3 (ADR-0007) decided one chain per user;
  relaxing it is a separate decision.
- **One role per user, global to the chain.** Not chosen: it cannot express branch-scoped roles.
- **Branch nullable for every role.** Not chosen: it would let a branch manager act on every branch,
  which contradicts the chain-isolation and least-privilege rules.
- **Deleting users.** Not chosen: it would break the audit trail and the reviewer references.
- **Django staff as a super-role that bypasses membership.** Not chosen: the staff flag is an
  operational flag, not tenant access, and bypassing tenant resolution is the leak this project is
  guarding against.
- **Enforcing the matrix only in PostgreSQL RLS.** Not chosen: RLS is defense in depth (D2,
  ADR-0008); the primary check stays in the DRF permission layer, and both are tested.

## Consequences
- P4 can write the "each role's allowed/denied actions tested" suite against a decided matrix.
- `PROJECT_DISCOVERY.md` section 3, `docs/design/ACCOUNTS_USER.md` section 4,
  `docs/DATABASE_DESIGN.md` (`membership`, `audit_log`), `docs/ARCHITECTURE_PROPOSAL.md` sections 8
  and 12, and the permission-matrix status in `docs/OPEN_QUESTIONS.md` are aligned with this ADR.
- A dedicated `audit` app becomes part of the P4 module list; FR-17 is no longer unassigned.
- The self-membership and last-admin rules are application-enforced; P4 must also decide whether they
  receive a database-level guard, and test whichever is chosen.
- Erasure by anonymization is decided in [ADR-0015](0015-data-protection-audit-and-logging.md): email
  and full_name are replaced, the user is deactivated, and the user id and audit rows remain.
- The Django admin risk stays open as a P4 implementation decision; this ADR names the risk and the
  acceptance test, not the mechanism.
- Q16 part 1 is decided in [ADR-0015](0015-data-protection-audit-and-logging.md); Q19 and Q20 were
  OPEN when this ADR was written and are now decided in
  [ADR-0016](0016-database-environments-roles-and-tenant-context.md) (cross-reference only; this ADR's
  decision text is unchanged).
- P4 follow-up (2026-12-11, cross-reference only): the Django admin mechanism is decided in
  [ADR-0016](0016-database-environments-roles-and-tenant-context.md) decision f, and the database-level
  membership guards and the last-admin/break-glass race rules are decided in
  [ADR-0017](0017-p4-schema-shape-and-deferrals.md) decision f. The permission matrix and the
  application-level rules above are unchanged.
