"""The batch B session-authentication endpoints (ADR-0013 D1, D4-D8).

Every test here uses the real database: sessions, users and the login timestamp are stored there.
PostgreSQL must be running (see the batch B plan, section 6).
"""

import json
import os
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.api.throttling import client_ip_key
from apps.accounts.authentication import SESSION_LOGIN_AT

pytestmark = pytest.mark.django_db

BACKEND_DIR = Path(__file__).resolve().parents[1]
PASSWORD = "correct-horse-battery-9"
User = get_user_model()


@pytest.fixture(autouse=True)
def _clean_cache(settings):
    """Every test starts with empty throttle counters, whatever ``CACHE_URL`` deploys.

    Throttling is tested as logic, so the tests pin LocMemCache: it needs no database, and a
    database-backed cache (CI's production-shaped ``CACHE_URL``) would make clearing a table a
    database access that these unit tests must not require.
    """
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def user(db):
    return User.objects.create_user("pharmacist@example.com", PASSWORD)


def csrf_token(client) -> str:
    response = client.get(reverse("auth-csrf"))
    assert response.status_code == 204
    return client.cookies["csrftoken"].value


def login(client, email="pharmacist@example.com", password=PASSWORD):
    token = csrf_token(client)
    return client.post(
        reverse("auth-login"),
        {"email": email, "password": password},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )


# --- CSRF endpoint (D5) --------------------------------------------------------------------------
def test_csrf_endpoint_is_get_only_and_returns_no_body():
    client = APIClient()
    response = client.get(reverse("auth-csrf"))
    assert response.status_code == 204
    assert response.content == b""
    assert "sessionid" not in response.cookies


@override_settings(CSRF_COOKIE_SECURE=False)
def test_csrf_cookie_flags_in_development():
    response = APIClient().get(reverse("auth-csrf"))
    cookie = response.cookies["csrftoken"]
    assert cookie["httponly"] is True
    assert cookie["samesite"] == "Lax"
    assert bool(cookie["secure"]) is False


@override_settings(CSRF_COOKIE_SECURE=True)
def test_csrf_cookie_is_secure_in_production():
    response = APIClient().get(reverse("auth-csrf"))
    cookie = response.cookies["csrftoken"]
    assert cookie["httponly"] is True
    assert bool(cookie["secure"]) is True


def test_csrf_endpoint_rejects_other_methods():
    response = APIClient().post(reverse("auth-csrf"))
    assert response.status_code == 405
    assert response.json()["code"] == "method_not_allowed"


def test_csrf_endpoint_rejects_query_parameters():
    response = APIClient().get(reverse("auth-csrf") + "?next=/")
    assert response.status_code == 400
    assert response.json()["code"] == "unsupported_query_parameter"


# --- Login (D6) ----------------------------------------------------------------------------------
def test_login_with_correct_credentials_sets_a_session(user):
    client = APIClient(enforce_csrf_checks=True)
    response = login(client)
    assert response.status_code == 200
    assert response.json() == {"id": user.id, "email": user.email}
    assert "sessionid" in response.cookies
    assert response.cookies["sessionid"]["httponly"] is True


def test_login_response_never_contains_the_password_or_its_hash(user):
    body = login(APIClient(enforce_csrf_checks=True)).content.decode()
    assert PASSWORD not in body
    assert "pbkdf2" not in body and "argon2" not in body and "scrypt" not in body


def test_wrong_password_is_401_authentication_failed(user):
    response = login(APIClient(enforce_csrf_checks=True), password="wrong-password-1")
    assert response.status_code == 401
    assert response.json() == {
        "detail": "Incorrect authentication credentials.",
        "code": "authentication_failed",
    }
    assert "sessionid" not in response.cookies


def test_unknown_email_is_indistinguishable_from_a_wrong_password(user):
    wrong = login(APIClient(enforce_csrf_checks=True), password="wrong-password-1")
    unknown = login(APIClient(enforce_csrf_checks=True), email="nobody@example.com")
    assert (unknown.status_code, unknown.json()) == (wrong.status_code, wrong.json())


def test_missing_field_is_400_validation_error(user):
    client = APIClient(enforce_csrf_checks=True)
    token = csrf_token(client)
    response = client.post(
        reverse("auth-login"), {"email": user.email}, format="json", HTTP_X_CSRFTOKEN=token
    )
    assert response.status_code == 400
    assert response.json()["code"] == "validation_error"


def test_malformed_email_is_400_validation_error(user):
    response = login(APIClient(enforce_csrf_checks=True), email="not-an-email")
    assert response.status_code == 400
    assert response.json()["code"] == "validation_error"


def test_login_without_a_csrf_token_is_403_csrf_failed(user):
    response = APIClient(enforce_csrf_checks=True).post(
        reverse("auth-login"), {"email": user.email, "password": PASSWORD}, format="json"
    )
    assert response.status_code == 403
    assert response.json()["code"] == "csrf_failed"


@override_settings(ROOT_URLCONF="tests.urls_csrf")
def test_csrf_failure_outside_the_api_returns_djangos_html_page():
    """The custom CSRF_FAILURE_VIEW must not replace Django's page for non-API paths."""
    response = APIClient(enforce_csrf_checks=True).post("/html-form/", {"field": "value"})
    assert response.status_code == 403
    assert response["Content-Type"].startswith("text/html")


def test_login_rejects_query_parameters(user):
    client = APIClient(enforce_csrf_checks=True)
    token = csrf_token(client)
    response = client.post(
        reverse("auth-login") + "?next=/",
        {"email": user.email, "password": PASSWORD},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert response.status_code == 400
    assert response.json()["code"] == "unsupported_query_parameter"


def test_login_rotates_the_session_key_and_stamps_login_at(user):
    client = APIClient(enforce_csrf_checks=True)
    session = client.session
    session["before_login"] = "x"
    session.save()
    old_session_key = client.cookies["sessionid"].value

    assert login(client).status_code == 200

    assert client.cookies["sessionid"].value != old_session_key
    assert SESSION_LOGIN_AT in client.session


def test_authenticated_requests_slide_the_idle_expiry(user):
    client = APIClient()
    client.force_login(user)
    session = client.session
    session.set_expiry(60)
    session.save()
    before = client.session.get_expiry_date()

    assert client.get(reverse("auth-me")).status_code == 200

    assert client.session.get_expiry_date() > before


# --- Me -------------------------------------------------------------------------------------------
def test_me_returns_only_the_requesters_own_id_and_email(db):
    owner = User.objects.create_user("owner@example.com", PASSWORD)
    other = User.objects.create_user("other@example.com", PASSWORD)
    client = APIClient()
    client.force_login(other)
    response = client.get(reverse("auth-me"))
    assert response.status_code == 200
    assert response.json() == {"id": other.id, "email": other.email}
    assert response.json()["id"] != owner.id


def test_me_is_403_not_authenticated_when_anonymous():
    response = APIClient().get(reverse("auth-me"))
    assert response.status_code == 403
    assert response.json()["code"] == "not_authenticated"


def test_me_rejects_query_parameters(user):
    client = APIClient()
    client.force_login(user)
    response = client.get(reverse("auth-me") + "?foo=1")
    assert response.status_code == 400
    assert response.json()["code"] == "unsupported_query_parameter"


# --- Logout ---------------------------------------------------------------------------------------
def test_logout_flushes_the_session_and_the_old_cookie_cannot_be_replayed(user):
    client = APIClient(enforce_csrf_checks=True)
    assert login(client).status_code == 200
    old_session_cookie = client.cookies["sessionid"].value

    token = client.cookies["csrftoken"].value  # rotated by login
    response = client.post(reverse("auth-logout"), HTTP_X_CSRFTOKEN=token)
    assert response.status_code == 204
    assert client.get(reverse("auth-me")).status_code == 403

    client.cookies["sessionid"] = old_session_cookie
    assert client.get(reverse("auth-me")).status_code == 403


def test_logout_requires_a_csrf_token(user):
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(user)
    response = client.post(reverse("auth-logout"))
    assert response.status_code == 403
    assert response.json()["code"] == "csrf_failed"


def test_anonymous_logout_is_403_not_authenticated():
    client = APIClient(enforce_csrf_checks=True)
    token = csrf_token(client)
    response = client.post(reverse("auth-logout"), HTTP_X_CSRFTOKEN=token)
    assert response.status_code == 403
    assert response.json()["code"] == "not_authenticated"


# --- D7: failed-login throttling -----------------------------------------------------------------
def _fail(client, email="pharmacist@example.com"):
    return login(client, email=email, password="wrong-password-1")


def test_account_limit_returns_429_with_retry_after(settings, user):
    settings.LOGIN_THROTTLE_ACCOUNT_LIMIT = 2
    settings.LOGIN_THROTTLE_IP_LIMIT = 100
    client = APIClient(enforce_csrf_checks=True)
    assert _fail(client).status_code == 401
    assert _fail(client).status_code == 401
    response = _fail(client)
    assert response.status_code == 429
    assert response.json() == {"detail": "Too many requests.", "code": "throttled"}
    assert int(response.headers["Retry-After"]) >= 1


def test_a_successful_login_resets_the_account_counter(settings, user):
    settings.LOGIN_THROTTLE_ACCOUNT_LIMIT = 2
    settings.LOGIN_THROTTLE_IP_LIMIT = 100
    client = APIClient(enforce_csrf_checks=True)
    assert _fail(client).status_code == 401
    assert login(client).status_code == 200
    assert _fail(client).status_code == 401
    assert _fail(client).status_code == 401
    assert _fail(client).status_code == 429


def test_another_account_is_not_affected(settings, user):
    other = User.objects.create_user("other@example.com", PASSWORD)
    settings.LOGIN_THROTTLE_ACCOUNT_LIMIT = 1
    settings.LOGIN_THROTTLE_IP_LIMIT = 100
    client = APIClient(enforce_csrf_checks=True)
    assert _fail(client).status_code == 401
    assert _fail(client).status_code == 429
    assert _fail(client, email=other.email).status_code == 401


def test_ip_limit_triggers_across_accounts(settings, user):
    other = User.objects.create_user("other@example.com", PASSWORD)
    settings.LOGIN_THROTTLE_ACCOUNT_LIMIT = 100
    settings.LOGIN_THROTTLE_IP_LIMIT = 2
    client = APIClient(enforce_csrf_checks=True)
    assert _fail(client).status_code == 401
    assert _fail(client, email=other.email).status_code == 401
    assert _fail(client).status_code == 429


def test_counters_expire_after_the_window(settings, user):
    settings.LOGIN_THROTTLE_ACCOUNT_LIMIT = 1
    settings.LOGIN_THROTTLE_IP_LIMIT = 100
    settings.LOGIN_THROTTLE_WINDOW_SECONDS = 1
    client = APIClient(enforce_csrf_checks=True)
    assert _fail(client).status_code == 401
    assert _fail(client).status_code == 429
    time.sleep(1.1)
    assert _fail(client).status_code == 401  # the window is over: a fresh failure, not a 429


def test_x_forwarded_for_does_not_change_the_ip_key(settings, user):
    settings.LOGIN_THROTTLE_ACCOUNT_LIMIT = 100
    settings.LOGIN_THROTTLE_IP_LIMIT = 1
    client = APIClient(enforce_csrf_checks=True)
    token = csrf_token(client)
    client.post(
        reverse("auth-login"),
        {"email": user.email, "password": "wrong-password-1"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
        HTTP_X_FORWARDED_FOR="203.0.113.7",
    )
    token = client.cookies["csrftoken"].value
    response = client.post(
        reverse("auth-login"),
        {"email": user.email, "password": "wrong-password-1"},
        format="json",
        HTTP_X_CSRFTOKEN=token,
        HTTP_X_FORWARDED_FOR="198.51.100.9",
    )
    assert response.status_code == 429


def test_ip_key_is_the_remote_address():
    class Request:
        META = {"REMOTE_ADDR": "127.0.0.1", "HTTP_X_FORWARDED_FOR": "203.0.113.7"}

    assert client_ip_key(Request()) == "login_fail:ip:127.0.0.1"


# --- D8: absolute session lifetime --------------------------------------------------------------
def test_expired_absolute_lifetime_is_401_session_expired(user):
    client = APIClient()
    client.force_login(user)
    session = client.session
    session[SESSION_LOGIN_AT] = (timezone.now() - timedelta(hours=9)).isoformat()
    session.save()

    response = client.get(reverse("auth-me"))
    assert response.status_code == 401
    assert response.json() == {
        "detail": "Your session has expired. Please sign in again.",
        "code": "session_expired",
    }
    assert client.get(reverse("auth-me")).status_code == 403  # the session was flushed


def test_a_fresh_absolute_lifetime_is_accepted(user):
    client = APIClient()
    client.force_login(user)
    assert client.get(reverse("auth-me")).status_code == 200


def test_a_session_without_login_at_is_treated_as_expired(user):
    client = APIClient()
    client.force_login(user)
    session = client.session
    del session[SESSION_LOGIN_AT]
    session.save()
    assert client.get(reverse("auth-me")).status_code == 401


def test_a_malformed_login_at_is_treated_as_expired(user):
    client = APIClient()
    client.force_login(user)
    session = client.session
    session[SESSION_LOGIN_AT] = "not-a-timestamp"
    session.save()
    assert client.get(reverse("auth-me")).status_code == 401


def test_the_idle_timeout_still_ends_a_session(user):
    client = APIClient()
    client.force_login(user)
    session = client.session
    session.set_expiry(-1)  # in the past: the idle timeout has elapsed
    session.save()
    response = client.get(reverse("auth-me"))
    assert response.status_code == 403
    assert response.json()["code"] == "not_authenticated"


# --- D4/D8: settings ----------------------------------------------------------------------------
def _settings_snapshot(debug: str) -> dict:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("INVENTORY_", "FRESHNESS_", "DJANGO_DEBUG"))
    }
    env["DJANGO_DEBUG"] = debug
    env["DJANGO_SECRET_KEY"] = "test-only-secret"
    env["DATABASE_URL"] = "postgres://user:pass@127.0.0.1:1/unused"
    names = {
        "SESSION_COOKIE_SECURE": "session_secure",
        "CSRF_COOKIE_SECURE": "csrf_secure",
        "SESSION_COOKIE_HTTPONLY": "session_httponly",
        "SESSION_COOKIE_SAMESITE": "session_samesite",
        "SESSION_COOKIE_AGE": "session_age",
        "SESSION_SAVE_EVERY_REQUEST": "save_every_request",
        "SESSION_EXPIRE_AT_BROWSER_CLOSE": "expire_at_browser_close",
        "SESSION_ENGINE": "session_engine",
    }
    code = (
        "import django, json, os;"
        "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings');"
        "django.setup();"
        "from django.conf import settings as s;"
        f"print(json.dumps({{out: getattr(s, name) for name, out in {names!r}.items()}}))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=BACKEND_DIR, env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("debug", ["false", "False", "0", ""])
def test_production_cookies_are_secure(debug):
    snapshot = _settings_snapshot(debug)
    assert snapshot["session_secure"] is True
    assert snapshot["csrf_secure"] is True


def test_development_cookies_are_not_secure():
    snapshot = _settings_snapshot("true")
    assert snapshot["session_secure"] is False
    assert snapshot["csrf_secure"] is False


def test_session_policy_settings():
    snapshot = _settings_snapshot("true")
    assert snapshot["session_httponly"] is True
    assert snapshot["session_samesite"] == "Lax"
    assert snapshot["session_age"] == 1800
    assert snapshot["save_every_request"] is False
    assert snapshot["expire_at_browser_close"] is True
    assert snapshot["session_engine"] == "django.contrib.sessions.backends.db"
