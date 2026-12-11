"""Q19: only a pytest-django ``test_`` database may be used (ADR-0016 a). Database-free."""

import pytest
from django.conf import settings

from config.q19_guard import (
    UnsafeTestDatabase,
    check_environment,
    is_disposable_test_name,
    validate_test_database,
)

HOST = "localhost"


def test_q19_guard_refuses_a_non_test_database():
    for name in ("pharmacy", "pharmacy_test", "test", "test_", "", None):
        with pytest.raises(UnsafeTestDatabase):
            validate_test_database(name, host=HOST)
    assert validate_test_database("test_pharmacy", host=HOST) == "test_pharmacy"

    # --reuse-db must never turn a non-test database into an accepted one.
    with pytest.raises(UnsafeTestDatabase, match="reuse-db"):
        validate_test_database("pharmacy", host=HOST, reuse_db=True)
    assert validate_test_database("test_pharmacy", host=HOST, reuse_db=True) == "test_pharmacy"


def test_q19_guard_accepts_pytest_django_test_name(monkeypatch):
    """The guard reads TEST["NAME"], not the development name and not a ``_test`` suffix."""
    assert is_disposable_test_name("test_pharmacy")
    assert not is_disposable_test_name("pharmacy_test")

    monkeypatch.setitem(settings.DATABASES["default"], "TEST", {"NAME": "test_pharmacy"})
    monkeypatch.setitem(settings.DATABASES["default"], "HOST", HOST)
    monkeypatch.setattr(settings, "DEBUG", True)

    assert check_environment() == "test_pharmacy"
    assert check_environment(reuse_db=True) == "test_pharmacy"

    # A development database, even one whose name ends in _test, is refused.
    monkeypatch.setitem(settings.DATABASES["default"], "TEST", {"NAME": "pharmacy_test"})
    with pytest.raises(UnsafeTestDatabase):
        check_environment(reuse_db=True)

    # Development also refuses a remote host; CI and Compose use a loopback service.
    monkeypatch.setitem(settings.DATABASES["default"], "TEST", {"NAME": "test_pharmacy"})
    monkeypatch.setitem(settings.DATABASES["default"], "HOST", "db.example.com")
    with pytest.raises(UnsafeTestDatabase, match="loopback"):
        check_environment()

    monkeypatch.setattr(settings, "DEBUG", False)
    assert check_environment() == "test_pharmacy"
