"""Interim API authentication policy (audit finding F3).

D3 (session cookie) is accepted in ADR-0008; this is the interim policy from audit F3.

Policy under test:
* DRF authenticates with sessions only: Basic authentication is NOT enabled.
* The browsable API renders only when DJANGO_DEBUG is true; JSON only otherwise.
* The public health endpoint disables authentication entirely.

Most tests' data paths are database-free: they run the real middleware stack and DRF's real
``SessionAuthentication`` with a session cookie, and replace only the user lookup. The request
transaction itself needs the test database, so the module is marked ``django_db``. One extra test
uses a real user row and ``force_login`` and runs only when the PostgreSQL tests are enabled.
"""

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import update_last_login
from django.contrib.auth.signals import user_logged_in
from django.http import JsonResponse
from django.urls import path, reverse
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.test import APIClient
from rest_framework.views import APIView

from apps.accounts.models import User
from config.health import health

# TenantContextMiddleware opens a request transaction, so every request test needs the test DB even
# when its data path is database-free (the user lookup is still replaced in most tests).
pytestmark = pytest.mark.django_db

BACKEND_DIR = Path(__file__).resolve().parents[1]
SESSION_AUTH = "apps.accounts.authentication.AbsoluteSessionAuthentication"
JSON_RENDERER = "rest_framework.renderers.JSONRenderer"
BROWSABLE_RENDERER = "rest_framework.renderers.BrowsableAPIRenderer"

RUN_DB_TESTS = os.environ.get("RUN_DB_CONSTRAINT_TESTS") == "1"
needs_database = pytest.mark.skipif(
    not RUN_DB_TESTS,
    reason="Needs an ISOLATED PostgreSQL; set RUN_DB_CONSTRAINT_TESTS=1 (never use production).",
)


# --- A test-only protected endpoint that uses the project defaults and nothing else ---------------
class Protected(APIView):
    """No authentication/permission overrides: it must behave exactly like a future endpoint."""

    def get(self, request):
        return Response({"user": request.user.email})

    def post(self, request):
        return Response({"user": request.user.email})


def plain_django_view(request):  # not DRF: used to check that the URLconf override is active
    return JsonResponse({"ok": True})


urlpatterns = [
    path("protected/", Protected.as_view(), name="protected"),
    path("plain/", plain_django_view, name="plain"),
    path("api/v1/health/", health, name="health"),
]


@pytest.fixture
def api_urls(settings):
    """Serve the test-only endpoints by using this module as the URLconf."""
    settings.ROOT_URLCONF = __name__


@pytest.fixture
def credential_checks(monkeypatch):
    """Make ONE valid email/password pair exist and count every credential check.

    If Basic authentication were enabled, a request carrying these credentials would authenticate.
    """
    calls = []
    valid_user = User(id=2, email="basic@x.com", is_active=True)

    def authenticate(self, request, username=None, password=None, **kwargs):
        calls.append(username)
        if username == "basic@x.com" and password == "right-password":
            return valid_user
        return None

    monkeypatch.setattr(ModelBackend, "authenticate", authenticate)
    return calls


def basic_header(username, password):
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    return {"HTTP_AUTHORIZATION": f"Basic {token}"}


@pytest.fixture
def session_user(monkeypatch, settings):
    """A user who is logged in through a real session cookie, without any database access.

    Signed-cookie sessions store the session in the cookie itself; only the user lookup and the
    ``last_login`` update (both would hit the database) are replaced.
    """
    settings.SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
    user = User(id=1, email="session@x.com", is_active=True)
    monkeypatch.setattr(ModelBackend, "get_user", lambda self, pk: user if str(pk) == "1" else None)
    user_logged_in.disconnect(update_last_login, dispatch_uid="update_last_login")
    yield user
    user_logged_in.connect(update_last_login, dispatch_uid="update_last_login")


# --- Configuration ------------------------------------------------------------------------------
def test_default_authentication_is_session_only():
    classes = [cls.__name__ for cls in api_settings.DEFAULT_AUTHENTICATION_CLASSES]
    assert classes == ["AbsoluteSessionAuthentication"]


def test_basic_authentication_is_not_an_effective_default():
    names = {cls.__name__ for cls in api_settings.DEFAULT_AUTHENTICATION_CLASSES}
    assert "BasicAuthentication" not in names
    assert "TokenAuthentication" not in names


def test_deny_by_default_permission_is_unchanged():
    assert [cls.__name__ for cls in api_settings.DEFAULT_PERMISSION_CLASSES] == ["IsAuthenticated"]
    assert Protected.permission_classes == [IsAuthenticated]


def _settings_in_fresh_interpreter(debug_value):
    """REST_FRAMEWORK as computed at import time with an explicit DJANGO_DEBUG.

    Needs a subprocess: the setting is computed once at import, and the test runner overrides
    DEBUG afterwards, so an in-process check would depend on the developer's own .env file.
    """
    env = {**os.environ, "DJANGO_DEBUG": debug_value}
    env.setdefault("DJANGO_SECRET_KEY", "test-only-secret")
    env.setdefault("DATABASE_URL", "postgres://user:pass@127.0.0.1:1/unused")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json, config.settings as s; print(json.dumps(s.REST_FRAMEWORK))",
        ],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("debug_value", ["false", "False", "0", "", "garbage"])
def test_renderers_are_json_only_unless_debug_is_true(debug_value):
    config = _settings_in_fresh_interpreter(debug_value)
    assert config["DEFAULT_RENDERER_CLASSES"] == [JSON_RENDERER]
    assert config["DEFAULT_AUTHENTICATION_CLASSES"] == [SESSION_AUTH]


@pytest.mark.parametrize("debug_value", ["true", "True", "1"])
def test_browsable_api_is_enabled_only_in_development(debug_value):
    config = _settings_in_fresh_interpreter(debug_value)
    assert config["DEFAULT_RENDERER_CLASSES"] == [JSON_RENDERER, BROWSABLE_RENDERER]
    assert config["DEFAULT_AUTHENTICATION_CLASSES"] == [SESSION_AUTH]


# --- Protected endpoint behaviour ---------------------------------------------------------------
def test_urlconf_override_serves_the_test_endpoints(api_urls):
    assert reverse("protected") == "/protected/"
    assert APIClient().get("/plain/").json() == {"ok": True}


def test_anonymous_request_is_denied(api_urls):
    assert APIClient().get("/protected/").status_code == 403


def test_basic_credentials_cannot_authenticate_a_protected_endpoint(api_urls, credential_checks):
    response = APIClient().get("/protected/", **basic_header("basic@x.com", "right-password"))
    assert response.status_code == 403
    assert credential_checks == []  # the credentials were never even checked


def test_invalid_basic_credentials_are_ignored(api_urls, credential_checks):
    response = APIClient().get("/protected/", **basic_header("basic@x.com", "wrong"))
    assert response.status_code == 403
    assert credential_checks == []


def test_session_cookie_authenticates_a_protected_endpoint(api_urls, session_user):
    client = APIClient()
    client.force_login(session_user)
    response = client.get("/protected/")
    assert response.status_code == 200
    assert response.json() == {"user": "session@x.com"}


def test_inactive_session_user_is_denied(api_urls, session_user):
    client = APIClient()
    client.force_login(session_user)
    session_user.is_active = False
    assert client.get("/protected/").status_code == 403


# --- CSRF enforcement for unsafe requests, independent of the above -----------------------------
def test_unsafe_request_with_a_session_requires_a_csrf_token(api_urls, session_user):
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(session_user)
    assert client.get("/protected/").status_code == 200  # safe methods need no token
    response = client.post("/protected/")
    assert response.status_code == 403
    assert "CSRF" in response.json()["detail"]


def test_unsafe_request_with_a_valid_csrf_token_is_accepted(api_urls, session_user):
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(session_user)
    token = "a" * 32
    client.cookies["csrftoken"] = token
    response = client.post("/protected/", HTTP_X_CSRFTOKEN=token)
    assert response.status_code == 200


def test_unsafe_request_with_a_wrong_csrf_token_is_denied(api_urls, session_user):
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(session_user)
    client.cookies["csrftoken"] = "a" * 32
    assert client.post("/protected/", HTTP_X_CSRFTOKEN="b" * 32).status_code == 403


# --- Health endpoint: public, and never inspects credentials (database replaced by a stub) -------
class _FakeCursor:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql):
        self.sql = sql


class _FakeConnection:
    def cursor(self):
        return _FakeCursor()


class _BrokenConnection:
    def cursor(self):
        raise RuntimeError("database unavailable")


@pytest.fixture
def healthy_database(monkeypatch):
    monkeypatch.setattr("config.health.connection", _FakeConnection())


def test_health_is_public(healthy_database):
    response = APIClient().get(reverse("health"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": True}


def test_health_ignores_basic_credentials(healthy_database, credential_checks):
    for header in (basic_header("basic@x.com", "right-password"), basic_header("x@x.com", "bad")):
        response = APIClient().get(reverse("health"), **header)
        assert response.status_code == 200
    assert credential_checks == []


def test_health_ignores_an_unknown_session_cookie(healthy_database):
    # The cookie is well formed but unknown: the middleware resolves it to an anonymous user and
    # the public health route still answers 200.
    client = APIClient()
    client.cookies["sessionid"] = "a" * 32  # well-formed key (would be looked up in the DB)
    assert client.get(reverse("health")).status_code == 200


def test_health_is_public_with_a_logged_in_session(
    api_urls, healthy_database, session_user, monkeypatch
):
    """The tenant middleware resolves the session once (ADR-0016 d); health stays public.

    Before batch 1 the health route never touched the session. The middleware now reads
    ``request.user`` on every request to set ``app.current_user``, so a valid cookie costs
    exactly one lookup and the endpoint still answers 200.
    """
    lookups = []

    def counting_get_user(self, pk):
        lookups.append(pk)
        return session_user

    monkeypatch.setattr(ModelBackend, "get_user", counting_get_user)
    client = APIClient()
    client.force_login(session_user)
    assert client.get(reverse("health")).status_code == 200
    assert lookups == [1]
    # control: the same cookie resolves the user again on a protected endpoint
    assert client.get("/protected/").status_code == 200
    assert lookups == [1, 1]


def test_health_rejects_unsafe_methods(healthy_database):
    assert APIClient().post(reverse("health")).status_code == 405


def test_health_reports_a_database_failure(monkeypatch):
    monkeypatch.setattr("config.health.connection", _BrokenConnection())
    response = APIClient().get(reverse("health"))
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": False}


# --- Real user and real database: session login works, Basic credentials still do not ------------
@needs_database
@pytest.mark.django_db
def test_force_login_with_a_real_user_and_basic_credentials_for_the_same_user(api_urls):
    user = User.objects.create_user("real@x.com", "right-password")
    client = APIClient()
    basic = basic_header("real@x.com", "right-password")
    assert client.get("/protected/", **basic).status_code == 403
    client.force_login(user)
    response = client.get("/protected/")
    assert response.status_code == 200
    assert response.json() == {"user": "real@x.com"}
