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
DATABASES = {"default": env.db("DATABASE_URL")}
# Bound every connection attempt so an unreachable host fails in seconds, not minutes.
# ``setdefault`` keeps a ``?connect_timeout=`` given in DATABASE_URL, so one environment can
# tighten or relax the limit without a code change.
DATABASES["default"].setdefault("OPTIONS", {}).setdefault("connect_timeout", DB_CONNECT_TIMEOUT)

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

# Browsable API only in development: JSON-only everywhere else. DEBUG defaults to False and
# unparseable values (e.g. "garbage") also give False, so the safe state is the default.
_API_RENDERERS = ["rest_framework.renderers.JSONRenderer"]
if DEBUG:
    _API_RENDERERS.append("rest_framework.renderers.BrowsableAPIRenderer")

REST_FRAMEWORK = {
    # INTERIM (audit F3): session cookies only. This is NOT the D3 decision (D3 stays PROVISIONAL);
    # Basic auth is intentionally not enabled. Revisit when D3 is decided.
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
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
