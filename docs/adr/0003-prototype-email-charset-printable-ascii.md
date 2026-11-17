# ADR-0003: Prototype email charset is printable ASCII only

## Status
Accepted for the **prototype only** - 2026-11-17, owner decision on Q21. Internationalized addresses are
**deferred to P9**; this ADR does not settle them.

## Context
Case-insensitive comparison and Unicode normalization of emails are hard to make safe (look-alike
characters, invisible characters, locale-dependent behaviour). The prototype needs a safe, simple rule.

## Decision
Emails use printable ASCII only (`!` to `~`, 94 characters). Normalization order: NFKC, strip, lower-case,
NFKC, then ASCII validation. The rule is enforced in `UserManager`, `clean()`, `save()` and by a database
`CHECK` using `TRANSLATE(email, <the 94 characters>, '') = ''`. Internationalized domains must be entered
explicitly as IDNA/Punycode (`xn--...`); nothing is converted automatically.

## Alternatives
- A regex character range such as `^[\x21-\x7e]+$`: PostgreSQL documents ranges as collating-sequence
  dependent, so it was rejected in favour of `TRANSLATE`, which has no ranges.
- Full Unicode support with IDNA 2008: deferred (needs a library, homograph handling, display strategy).

## Consequences
- Users with non-ASCII addresses must use Punycode in the prototype.
- Punycode homograph domains cannot be detected here.
- The `TRANSLATE` constraint was first reviewed offline and then **executed on PostgreSQL 17 in disposable CI infrastructure** (GitHub Actions run 44167125574 (commit 2368dee)): the SQL expression agreed with the Python rule for every probed code point and the server encoding was UTF8. It was **not** verified on a local PostgreSQL, Docker, Supabase or production, nor on other PostgreSQL versions or locale/collation configurations.
