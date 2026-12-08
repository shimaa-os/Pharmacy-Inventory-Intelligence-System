"""The development-user command and the fail-closed start-up checks (ADR-0013 D2, D3, D7)."""

from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from apps.accounts.checks import check_login_throttle_cache, validate_dev_user_chain
from apps.accounts.models import User

PASSWORD = "correct-horse-battery-9"
LOCMEM = "django.core.cache.backends.locmem.LocMemCache"


def run_command(**kwargs):
    out = StringIO()
    call_command("create_dev_user", stdout=out, **kwargs)
    return out.getvalue()


@pytest.mark.django_db
def test_create_dev_user_creates_a_hashed_user(monkeypatch):
    monkeypatch.setenv("DEV_USER_PASSWORD", PASSWORD)
    with override_settings(DEBUG=True, DEV_USER_EMAIL="dev@example.com"):
        output = run_command()

    user = User.objects.get(email="dev@example.com")
    assert user.check_password(PASSWORD)
    assert user.password != PASSWORD
    assert PASSWORD not in output
    assert "dev@example.com" in output


@pytest.mark.django_db
def test_create_dev_user_is_safe_to_run_twice(monkeypatch):
    monkeypatch.setenv("DEV_USER_PASSWORD", PASSWORD)
    with override_settings(DEBUG=True, DEV_USER_EMAIL="dev@example.com"):
        run_command()
        monkeypatch.setenv("DEV_USER_PASSWORD", "another-long-password-7")
        output = run_command()

    assert User.objects.filter(email="dev@example.com").count() == 1
    user = User.objects.get(email="dev@example.com")
    assert user.check_password("another-long-password-7")
    assert "another-long-password-7" not in output


@pytest.mark.django_db
def test_create_dev_user_refuses_when_debug_is_false(monkeypatch):
    monkeypatch.setenv("DEV_USER_PASSWORD", PASSWORD)
    with override_settings(DEBUG=False), pytest.raises(CommandError, match="DEBUG is false"):
        run_command()


@pytest.mark.django_db
def test_create_dev_user_refuses_without_a_password(monkeypatch):
    monkeypatch.delenv("DEV_USER_PASSWORD", raising=False)
    with override_settings(DEBUG=True), pytest.raises(CommandError, match="DEV_USER_PASSWORD"):
        run_command()


@pytest.mark.django_db
def test_create_dev_user_refuses_a_password_that_fails_the_validators(monkeypatch):
    monkeypatch.setenv("DEV_USER_PASSWORD", "12345678")
    with override_settings(DEBUG=True), pytest.raises(CommandError, match="validators"):
        run_command()
    assert not User.objects.exists()


@pytest.mark.django_db
def test_create_dev_user_refuses_an_invalid_email(monkeypatch):
    monkeypatch.setenv("DEV_USER_PASSWORD", PASSWORD)
    with (
        override_settings(DEBUG=True, DEV_USER_EMAIL="not-an-email"),
        pytest.raises(CommandError, match="DEV_USER_EMAIL"),
    ):
        run_command()


# --- D3: the development user's chain ------------------------------------------------------------
def test_chain_check_is_skipped_when_the_inventory_api_is_off(settings):
    settings.INVENTORY = None
    settings.DEV_USER_CHAIN_ID = "chain-01"
    assert validate_dev_user_chain() is None


def test_chain_check_requires_the_setting_when_inventory_is_on(settings):
    settings.INVENTORY = SimpleNamespace(chain_id="chain-01")
    settings.DEV_USER_CHAIN_ID = None
    with pytest.raises(ImproperlyConfigured, match="DEV_USER_CHAIN_ID is required"):
        validate_dev_user_chain()


def test_chain_check_rejects_a_mismatch(settings):
    settings.INVENTORY = SimpleNamespace(chain_id="chain-01")
    settings.DEV_USER_CHAIN_ID = "chain-02"
    with pytest.raises(ImproperlyConfigured, match="does not match"):
        validate_dev_user_chain()


def test_chain_check_accepts_a_match(settings):
    settings.INVENTORY = SimpleNamespace(chain_id="chain-01")
    settings.DEV_USER_CHAIN_ID = "chain-01"
    assert validate_dev_user_chain() is None


# --- D7: the production cache check -------------------------------------------------------------
def test_cache_check_is_skipped_in_development(settings):
    settings.DEBUG = True
    settings.CACHES = {"default": {"BACKEND": LOCMEM}}
    assert check_login_throttle_cache(None) == []


def test_cache_check_rejects_locmem_in_production(settings):
    settings.DEBUG = False
    settings.CACHES = {"default": {"BACKEND": LOCMEM}}
    errors = check_login_throttle_cache(None)
    assert [error.id for error in errors] == ["accounts.E010"]


def test_cache_check_rejects_the_dummy_cache_in_production(settings):
    settings.DEBUG = False
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}}
    assert [error.id for error in check_login_throttle_cache(None)] == ["accounts.E010"]


def test_cache_check_accepts_a_shared_backend(settings):
    settings.DEBUG = False
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache"}}
    assert check_login_throttle_cache(None) == []


def test_the_password_is_never_a_django_setting():
    from django.conf import settings

    assert not hasattr(settings, "DEV_USER_PASSWORD")
