"""Framework-independent domain types (ADR-0005).

Rules:
- Import only the Python standard library and other ``domain`` modules.
- No Django, DRF, psycopg, django-environ, ``apps.*``, ``config``, or HTTP/database clients.
- No business rules, thresholds or default policy values here: policies are passed in by the caller.
- Products are identified by opaque string ids, never by database ids.
- Enforced by ``tests/domain/test_independence.py``.

Contents: ``freshness`` (inventory data freshness), ``coverage`` (stock coverage),
``matching`` (medication matching). ``freshness`` also holds ``assess_freshness`` (P3, ADR-0013);
the other modules are data types only so far; the functions named in the
module docstrings are contracts to be implemented in later phases (P5 and P6).
"""
