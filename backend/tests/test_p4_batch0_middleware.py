"""Batch 0: the request transaction and the probe GUC (ADR-0016 d).

The full user/chain resolution is batch 1. These tests prove the transaction wrapper, the GUC's
transaction-local lifetime and that a reused connection does not leak a previous request's setting.
"""

import os

import psycopg
import pytest
from django.db import connections
from django.test import RequestFactory, override_settings

from apps.tenancy.middleware import PROBE_GUC, TenantContextMiddleware

RUN_DB_TESTS = os.environ.get("RUN_DB_CONSTRAINT_TESTS") == "1"
requires_db = pytest.mark.skipif(
    not RUN_DB_TESTS,
    reason="Needs an ISOLATED PostgreSQL; set RUN_DB_CONSTRAINT_TESTS=1 (never use production).",
)


def _probe_value():
    with connections["default"].cursor() as cursor:
        cursor.execute("SELECT current_setting(%s, true)", [PROBE_GUC])
        return cursor.fetchone()[0]


@override_settings(ROOT_URLCONF="tests.urls_probe")
@requires_db
@pytest.mark.django_db
def test_request_transaction_wraps_the_view(client):
    payload = client.get("/probe/").json()

    assert payload["in_atomic"] is True
    assert payload["probe"]
    # The middleware clears the setting before returning; the test's connection must not see it.
    assert _probe_value() in (None, "")


@requires_db
@pytest.mark.django_db
def test_connection_reuse_does_not_leak_the_probe():
    """Two middleware calls on one connection never see each other's request setting."""

    def responder(request):
        return {"probe": _probe_value()}

    middleware = TenantContextMiddleware(responder)
    factory = RequestFactory()

    first = middleware(factory.get("/"))["probe"]
    assert _probe_value() in (None, "")
    second = middleware(factory.get("/"))["probe"]

    assert first
    assert second
    assert first != second
    assert _probe_value() in (None, "")


@requires_db
@pytest.mark.django_db
def test_set_local_outside_atomic_is_a_noop():
    """SELECT set_config(..., true) outside a transaction is a no-op, not a session leak."""
    database = connections["default"].settings_dict
    with psycopg.connect(
        dbname=database["NAME"],
        user=database["USER"],
        password=database["PASSWORD"],
        host=database["HOST"],
        port=database["PORT"],
        autocommit=True,
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config(%s, %s, true)", [PROBE_GUC, "leak"])
            cursor.execute("SELECT current_setting(%s, true)", [PROBE_GUC])
            assert cursor.fetchone()[0] in (None, "")
