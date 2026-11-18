"""The health view reports a database failure without leaking details, and logs the cause.

Database-free: ``connection.cursor`` is replaced, so no connection is attempted.
"""

import logging

from django.db import OperationalError
from rest_framework.test import APIRequestFactory

from config import health as health_module


def failing_cursor(*args, **kwargs):
    raise OperationalError("secret-detail: connection to server at db failed")


def test_health_logs_the_cause_of_a_database_failure(monkeypatch, caplog):
    monkeypatch.setattr(health_module.connection, "cursor", failing_cursor)
    with caplog.at_level(logging.ERROR, logger="config.health"):
        response = health_module.health(APIRequestFactory().get("/api/v1/health/"))

    assert response.status_code == 503
    assert response.data == {"status": "degraded", "database": False}
    records = [r for r in caplog.records if r.name == "config.health"]
    assert len(records) == 1
    assert records[0].levelno == logging.ERROR
    assert records[0].exc_info is not None  # the traceback is logged
    assert "secret-detail" in caplog.text  # the cause is available to operators in the log


def test_health_response_does_not_leak_the_error_details(monkeypatch):
    monkeypatch.setattr(health_module.connection, "cursor", failing_cursor)
    response = health_module.health(APIRequestFactory().get("/api/v1/health/"))
    response.render()
    assert b"secret-detail" not in response.content
