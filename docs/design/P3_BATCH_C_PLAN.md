# P3 Batch C - the UI views

Status: **approved by owner instruction on 2026-12-08** ("merge and continue your work ...
finish your work"). It implements the batch C row of the approved P3 baseline
(`docs/design/P3_IMPLEMENTATION_PLAN.md`, section 8) with no new dependency. Review found one
contract defect the batch is the first consumer of: Django's pagination links were absolute URLs
pointing at the internal API host, so the browser left the same-origin proxy; they are now relative
paths, exactly as the schema already documented (`uri-reference`).

## 1. Scope

* branch list;
* product list with search and pagination;
* stock view per branch with freshness badges;
* empty and error states;
* the "decision support, not clinical advice" disclaimer in the shared footer.

The UI renders the `freshness` and `issue` fields the API returns. It contains no threshold, no
age calculation, no evaluation time and no way to choose a dataset or mode (P3 acceptance
criterion 2). The only time handling is formatting `as_of` for display.

## 2. Routes

| Route | Content |
|---|---|
| `/` | branches of the configured chain, each linking to its stock view |
| `/products` | paginated product list, searchable by name |
| `/branches/[branchId]` | paginated stock snapshot table for one branch |

The protected routes live in one Next.js route group, `app/(protected)/`, whose client layout
wraps them in a single `SessionGate`: it calls `me()` once, redirects to `/login?reason=expired`
on `401`, to `/login` on `403`, and shows the page error for anything else. The gate also renders
the header (app name, branches/products links, signed-in email, sign out). The login page and the
API proxy stay outside the group.

## 3. Files

| File | Purpose |
|---|---|
| `frontend/src/lib/inventory.ts` | typed calls for branches, products and snapshots; derives types from `@/api/schema` |
| `frontend/src/lib/format.ts` | `formatAsOf` only (Intl formatting; `null` becomes the em-dash string) |
| `frontend/src/components/session-gate.tsx` | session load, redirects, header and sign out |
| `frontend/src/components/freshness-badge.tsx` | badge for `fresh`, `stale`, `unknown`; the issue is shown as supporting text |
| `frontend/src/components/load-error.tsx` | the retryable error state shared by the lists and the session gate |
| `frontend/src/components/pagination.tsx` | previous/next controls built from the server's `previous`/`next` URLs |
| `frontend/src/components/disclaimer.tsx` | the approved disclaimer, rendered by the root layout footer |
| `frontend/src/components/views.module.css` | layout for the header, tables, badges, search form and pagination |
| `frontend/src/app/(protected)/layout.tsx` | the single `SessionGate` for all protected routes |
| `frontend/src/app/(protected)/page.tsx` | branch list (replaces the batch B session card) |
| `frontend/src/app/(protected)/products/page.tsx` | product list |
| `frontend/src/app/(protected)/branches/[branchId]/page.tsx` | stock view |
| `frontend/src/lib/strings.ts` | every new user-visible string |

No new dependency: the approved batch B list covers everything (Next, React, Vitest, Testing
Library). Styling stays plain CSS Modules; `globals.css` keeps only the reset and the palette.

## 4. Behaviour

1. **Branches.** `GET /api/v1/branches/`; the envelope's `results` are rendered as links. An empty
   list shows the empty state; a failed request shows the error state.
2. **Products.** The search form submits `GET /api/v1/products/?search=<value>` (the value is
   URL-encoded; an empty search is omitted). Pagination follows the server's `next`/`previous`
   URLs unchanged, so `page` and `search` cannot drift from the contract. A new search starts at
   page 1. The empty state distinguishes "no products" from "no match for this search".
3. **Stock.** `GET /api/v1/inventory/snapshots/?branch=<branchId>`; the table shows product,
   quantity, `as_of`, freshness and issue. The badge class comes only from the server's
   `freshness` value; an unknown value falls back to the neutral badge instead of guessing.
   Pagination follows `next`/`previous`. An unknown branch id is the API's `400` and shows the
   error state with a link back to the branch list.
4. **Session.** One `me()` call per page load through `SessionGate`; the same `401`/`403`
   handling as batch B. Sign out posts `/api/v1/auth/logout/` and replaces the route with
   `/login`.
5. **Empty and error states.** Each list has an empty state and a retryable error state
   (`role="alert"`, a retry button). Loading uses `role="status"`.

## 5. Tests

Backend: the pagination contract test now asserts that `next`/`previous` are same-origin paths
(`/api/v1/...`, no scheme or host), so a browser cannot bypass the proxy. The batch B drift test
already regenerates the full schema, including the inventory endpoints.

Frontend (Vitest + Testing Library, plain assertions only):

1. `inventory.test.ts`: builds the exact paths and query strings, returns the typed envelope, and
   propagates `ApiRequestError`.
2. `format.test.ts`: formats a timestamp and renders the em dash for `null`.
3. `freshness-badge.test.tsx`: renders each of the three states and the issue text; an unexpected
   value gets the neutral state.
4. `session-gate.test.tsx`: renders children for a session; redirects on `401` and `403`; shows
   the error state otherwise; sign out calls the API and redirects.
5. `(protected)/page.test.tsx` (branches): loading, list, empty, error with retry.
6. `(protected)/products/page.test.tsx`: search submits the encoded value and resets pagination;
   next/previous use the server URL; empty and no-match states; error state.
7. `(protected)/branches/[branchId]/page.test.tsx`: table rows, badge per row, `null` `as_of`,
   empty and error states.
8. The existing strings test keeps every visible string in `strings.ts`.

## 6. Gates

1. `npm test`, `npm run check:types`, `npm run check:api-types`, `npm run build`.
2. Backend `pytest`, `ruff check`, `ruff format --check` (the drift test now covers the inventory
   schema).
3. Independent review of the batch C diff, commit, push, PR, CI, merge.

## 7. Out of scope

Playwright, the Compose `web` service and the `Africa/Cairo` image check (batch D). No new
endpoint, no filter beyond the approved query parameters, no chart, forecast or alert view.
