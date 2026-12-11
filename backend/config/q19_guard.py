"""Q19 guard: the test suite only runs against a disposable ``test_`` database (ADR-0016 a).

The guard is deliberately independent of pytest so it can be unit-tested: it reads the resolved
pytest-django test name from ``DATABASES["default"]["TEST"]["NAME"]``, never a ``_test`` suffix.
"""

from django.conf import settings

TEST_PREFIX = "test_"
LOOPBACK_HOSTS = {"", "localhost", "127.0.0.1", "::1", "[::1]"}


class UnsafeTestDatabase(RuntimeError):
    """The resolved test database is not provably disposable."""


def is_disposable_test_name(name: object) -> bool:
    return isinstance(name, str) and name.startswith(TEST_PREFIX) and len(name) > len(TEST_PREFIX)


def is_loopback_host(host: object) -> bool:
    return isinstance(host, str) and host.lower() in LOOPBACK_HOSTS


def validate_test_database(
    name: object,
    *,
    host: object,
    reuse_db: bool = False,
    debug: bool = False,
) -> str:
    """Return the accepted test database name or raise ``UnsafeTestDatabase``.

    ``reuse_db`` is only meaningful together with a ``test_`` name: it never points the suite at a
    database that pytest-django would not have created as disposable. In development (``DEBUG``)
    a non-loopback host is refused, because a remote database cannot be proven disposable.
    """
    if not is_disposable_test_name(name):
        reason = " --reuse-db is allowed only for a test_ database." if reuse_db else ""
        raise UnsafeTestDatabase(
            f"Refusing test database {name!r}: a disposable database must start with "
            f"{TEST_PREFIX!r}.{reason} Set TEST_DATABASE_NAME or DATABASES['default']['TEST']"
            "['NAME'] to a disposable test_ database; never run tests against development or"
            " production data."
        )
    if debug and not is_loopback_host(host):
        raise UnsafeTestDatabase(
            f"Refusing test database host {host!r}: in development the guard accepts only a"
            " loopback PostgreSQL host. Never run tests against a remote database."
        )
    return name


def check_environment(*, reuse_db: bool = False) -> str:
    """Validate the active Django settings; called by pytest before the database session starts."""
    database = settings.DATABASES["default"]
    test = database.get("TEST") or {}
    name = test.get("NAME")
    return validate_test_database(
        name,
        host=database.get("HOST"),
        reuse_db=reuse_db,
        debug=bool(settings.DEBUG),
    )
