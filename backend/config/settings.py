"""Django settings. Configuration comes from environment variables (see .env.example)."""

from pathlib import Path

import environ

from apps.inventory.config import ENV_NAMES, load_inventory_config

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    # Seconds to wait for the database to accept a connection. psycopg's own default is 130 s
    # per address and Django tries two database names, so an unreachable host used to cost the
    # whole test suite ~520 s (diagnosed 2026-12-06). A reachable database connects in ms.
    DB_CONNECT_TIMEOUT=(int, 5),
)
environ.Env.read_env(BASE_DIR / ".env", overwrite=False)

# No default: the app must fail loudly if the secret is missing.
SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    # Domain modules (empty skeletons in P1-A)
    "apps.tenancy",
    "apps.accounts",
    "apps.audit",
    "apps.catalog",
    "apps.inventory",
    "apps.forecasting",
    "apps.alternatives",
    "apps.alerts",
    "apps.datagen",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.tenancy.middleware.TenantContextMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# PostgreSQL only (local Docker now; Supabase later = change DATABASE_URL).
DB_CONNECT_TIMEOUT = env.int("DB_CONNECT_TIMEOUT")
# Two aliases (ADR-0016 c): the API uses the app role; migrations, the seed loader and platform
# commands use the owner role. Both are required and have no default.
DATABASES = {
    "default": env.db("DATABASE_URL"),
    "admin": env.db("DATABASE_ADMIN_URL"),
}
# Bound every connection attempt so an unreachable host fails in seconds, not minutes.
# ``setdefault`` keeps a ``?connect_timeout=`` given in DATABASE_URL, so one environment can
# tighten or relax the limit without a code change.
DATABASE_DISABLE_SERVER_SIDE_CURSORS = env.bool(
    "DATABASE_DISABLE_SERVER_SIDE_CURSORS", default=False
)
for _alias in DATABASES:
    DATABASES[_alias].setdefault("OPTIONS", {}).setdefault("connect_timeout", DB_CONNECT_TIMEOUT)
    DATABASES[_alias]["DISABLE_SERVER_SIDE_CURSORS"] = DATABASE_DISABLE_SERVER_SIDE_CURSORS

# The disposable test database is created and migrated by scripts/test_db.py: pytest-django would
# otherwise need CREATEDB, which neither provisioned role has. The guard reads TEST["NAME"].
TEST_DATABASE_NAME = env.str("TEST_DATABASE_NAME", default=f"test_{DATABASES['default']['NAME']}")
DATABASES["default"].setdefault("TEST", {})["NAME"] = TEST_DATABASE_NAME
# scripts/test_db.py migrates the disposable database as the owner. pytest only reuses it, so the
# app role never needs CREATEDB and migrations never run as the runtime role.
DATABASES["default"]["TEST"]["MIGRATE"] = False
# Tests never connect through the admin alias; mirroring it onto default avoids pytest-django
# trying to create a second test database as the owner role (NOCREATEDB).
DATABASES["admin"]["TEST"] = {"MIRROR": "default"}

# Custom user model: must be set before the first migrate (see docs/design/ACCOUNTS_USER.md).
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Batch B authentication (ADR-0013 D2-D8) -----------------------------------------------------
# Cookies: HttpOnly and SameSite=Lax everywhere; Secure only when DEBUG is false (plain-HTTP
# development must still work). A test in a fresh interpreter asserts the production values.
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG

# The same-origin proxy forwards the browser's Origin. Django's CSRF check compares it with Host:
# without these trusted origins, a login through the proxy would fail even with a valid token. Both
# loopback spellings are trusted because both are usable in development (and in Compose).
CSRF_TRUSTED_ORIGINS = env.list(
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    default=["http://localhost:3000", "http://127.0.0.1:3000"],
)
# A CSRF failure on an auth view must be JSON, not Django's HTML page (config.api_errors).
CSRF_FAILURE_VIEW = "config.api_errors.csrf_failure"

# D8: 30 minutes idle, plus an independent 8-hour absolute lifetime. The authenticator slides the
# idle clock only on authenticated requests (`request.session.set_expiry`), so a public request with
# a session cookie neither loads nor saves it; the absolute clock is stamped once at login and never
# slides.
SESSION_COOKIE_AGE = 30 * 60
SESSION_SAVE_EVERY_REQUEST = False
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_ABSOLUTE_LIFETIME_SECONDS = 8 * 60 * 60

# D7: only failed login attempts count (apps.accounts.api.throttling).
LOGIN_THROTTLE_ACCOUNT_LIMIT = 5
LOGIN_THROTTLE_IP_LIMIT = 50
LOGIN_THROTTLE_WINDOW_SECONDS = 15 * 60
# Throttling lives in Django's cache. A per-process LocMemCache cannot enforce a limit across
# workers, so production refuses it (apps.accounts.checks); development keeps the default.
CACHES = {"default": env.cache("CACHE_URL", default="locmemcache://")}

# D2/D3: the development user. The password has no default and is read from the environment by the
# management command only; nothing here ever holds it.
DEV_USER_EMAIL = env.str("DEV_USER_EMAIL", default="dev@example.com")
DEV_USER_CHAIN_ID = env.str("DEV_USER_CHAIN_ID", default=None)

# Browsable API only in development: JSON-only everywhere else. DEBUG defaults to False and
# unparseable values (e.g. "garbage") also give False, so the safe state is the default.
_API_RENDERERS = ["rest_framework.renderers.JSONRenderer"]
if DEBUG:
    _API_RENDERERS.append("rest_framework.renderers.BrowsableAPIRenderer")

REST_FRAMEWORK = {
    # Session cookies only, with the D8 absolute lifetime enforced during authentication. This is
    # NOT the D3 decision (D3 stays PROVISIONAL); Basic auth is intentionally not enabled.
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.authentication.AbsoluteSessionAuthentication"
    ],
    # Deny by default; endpoints opt in explicitly (e.g. the health check).
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": _API_RENDERERS,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    # One error format for the whole API: {"detail": "...", "code": "..."} (ADR-0013).
    "EXCEPTION_HANDLER": "config.api_errors.exception_handler",
    # The API is JSON-only: ``?format=`` is not consumed by DRF, so the inventory views reject it
    # as an unsupported query parameter (ADR-0013 H10).
    "URL_FORMAT_OVERRIDE": None,
}

# P3 inventory read API (ADR-0013). None unless INVENTORY_DATA_DIR is set: then no URL is mounted
# and nothing is loaded. When it is set, a wrong value stops start-up (ImproperlyConfigured); the
# dataset files are validated in AppConfig.ready().
INVENTORY = load_inventory_config(
    {name: env.str(name, default=None) for name in ENV_NAMES}, debug=DEBUG
)

# Minimal logging (audit F10): application loggers write to the console with a timestamp, level and
# logger name. Only the project's own packages are configured; Django's and third-party loggers keep
# their defaults. No files, no JSON, no extra dependencies.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
    },
    "loggers": {
        "config": {"handlers": ["console"], "level": "INFO"},
        "apps": {"handlers": ["console"], "level": "INFO"},
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Pharmacy Inventory Intelligence API",
    "VERSION": "0.1.0",
}
