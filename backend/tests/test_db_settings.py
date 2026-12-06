"""The database connection is bounded in time. Database-free.

An unreachable host used to cost the suite ~520 s: psycopg's default connect timeout is 130 s
per address, and Django tries two addresses for two database names. See the diagnosis of
2026-12-06 in the P3 batch A review.
"""

from django.conf import settings


def test_the_default_database_bounds_every_connection_attempt():
    options = settings.DATABASES["default"]["OPTIONS"]
    assert "connect_timeout" in options
    assert int(options["connect_timeout"]) == int(settings.DB_CONNECT_TIMEOUT)


def test_the_connect_timeout_is_short_enough_to_fail_fast():
    """Not pinned to the literal 5: DB_CONNECT_TIMEOUT may legitimately override it."""
    timeout = int(settings.DATABASES["default"]["OPTIONS"]["connect_timeout"])
    assert 0 < timeout <= 30
