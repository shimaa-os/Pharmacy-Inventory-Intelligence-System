"""Fail before pytest-django can open a database when the test database is not disposable.

The test database is created and migrated once by ``scripts/test_db.py`` as the owner. pytest must
never run Django's ``setup_databases``/``migrate`` path: the app role has no ``CREATEDB`` and only
read-only ``SELECT`` on ``django_migrations``. The session fixture below only points the connection
at the prepared database, which is why ``--reuse-db`` and ``TEST["MIGRATE"] = False`` are
part of the approved bootstrap.
"""

import pytest

from config.q19_guard import UnsafeTestDatabase, check_environment


def pytest_configure(config):
    # The guard runs for every pytest invocation, including a database-free one: settings are
    # loaded anyway, and this keeps a misconfigured DATABASE_URL from reaching a remote server.
    reuse_db = bool(config.getoption("reuse_db", default=False))
    try:
        check_environment(reuse_db=reuse_db)
    except UnsafeTestDatabase as error:
        raise pytest.UsageError(str(error)) from error


@pytest.fixture(scope="session")
def django_db_setup(django_db_modify_db_settings, django_db_blocker):
    """Use the disposable database prepared by scripts/test_db.py; never create or migrate it."""
    from django.conf import settings as django_settings
    from django.db import connections

    with django_db_blocker.unblock():
        for alias, database in django_settings.DATABASES.items():
            test = database.get("TEST") or {}
            if test.get("MIRROR") or not test.get("NAME"):
                continue
            connection = connections[alias]
            connection.close()
            connection.settings_dict["NAME"] = test["NAME"]

        # The admin alias is a pytest-django MIRROR of "default"; without this it would keep
        # pointing at the real database (the first test to use it as owner exposed this).
        for alias, database in django_settings.DATABASES.items():
            mirror = (database.get("TEST") or {}).get("MIRROR")
            if not mirror:
                continue
            connection = connections[alias]
            connection.close()
            connection.settings_dict["NAME"] = connections[mirror].settings_dict["NAME"]

    yield

    for connection in connections.all():
        connection.close()
