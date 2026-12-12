"""Batch 0: the two roles, the two aliases and the idempotent grants.

The role/ownership tests run as ``pharmacy_app``. The provisioning test re-runs the real script and
the real grant command as ``pharmacy_owner`` against the prepared disposable database.
"""

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
from django.conf import settings
from django.db import connections

from apps.tenancy.grants import APP_TABLE_GRANTS, TENANT_TABLES

BACKEND_DIR = Path(__file__).resolve().parents[1]
RUN_DB_TESTS = os.environ.get("RUN_DB_CONSTRAINT_TESTS") == "1"
requires_db = pytest.mark.skipif(
    not RUN_DB_TESTS,
    reason="Needs an ISOLATED PostgreSQL; set RUN_DB_CONSTRAINT_TESTS=1 (never use production).",
)
requires_bootstrap = pytest.mark.skipif(
    not os.environ.get("DATABASE_BOOTSTRAP_URL"),
    reason="DATABASE_BOOTSTRAP_URL is required for the provisioning test.",
)

ADMIN_ALIAS_PATTERNS = (
    'connections["admin"]',
    "connections['admin']",
    'using("admin")',
    "using('admin')",
    'using="admin"',
    "using='admin'",
    "DATABASE_ADMIN_URL",
)


def _runtime_files():
    for root in (BACKEND_DIR / "apps", BACKEND_DIR / "config", BACKEND_DIR / "domain"):
        for path in root.rglob("*.py"):
            parts = set(path.parts)
            if "migrations" in parts or "management" in parts:
                continue
            if path == BACKEND_DIR / "config" / "settings.py":
                continue
            # The DEBUG-only admin is the one allowed runtime consumer (ADR-0016 f).
            if path.name == "admin.py":
                continue
            yield path


def _with_database(url: str, database: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{database}"))


def _test_environment() -> dict[str, str]:
    # pytest-django resolves the test name on the connection, not in settings.DATABASES.
    database = connections["default"].settings_dict["NAME"]
    env = os.environ.copy()
    env["DATABASE_URL"] = _with_database(env["DATABASE_URL"], database)
    env["DATABASE_ADMIN_URL"] = _with_database(env["DATABASE_ADMIN_URL"], database)
    env["DATABASE_BOOTSTRAP_URL"] = _with_database(env["DATABASE_BOOTSTRAP_URL"], database)
    return env


def _run(*arguments: str, env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, *arguments],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _role_attributes():
    with connections["default"].cursor() as cursor:
        cursor.execute(
            """
            SELECT rolname, rolcanlogin, rolsuper, rolbypassrls, rolcreatedb, rolcreaterole
            FROM pg_roles
            WHERE rolname IN ('pharmacy_owner', 'pharmacy_app')
            ORDER BY rolname
            """
        )
        return cursor.fetchall()


def _schema_owner():
    with connections["default"].cursor() as cursor:
        cursor.execute(
            "SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = 'public'"
        )
        return cursor.fetchone()[0]


def _app_grants():
    with connections["default"].cursor() as cursor:
        cursor.execute(
            """
            SELECT table_name, privilege_type
            FROM information_schema.role_table_grants
            WHERE grantee = 'pharmacy_app' AND table_schema = 'public'
            ORDER BY table_name, privilege_type
            """
        )
        return cursor.fetchall()


def test_two_database_urls_are_distinct_and_admin_is_not_runtime():
    default = settings.DATABASES["default"]
    admin = settings.DATABASES["admin"]
    assert default["USER"] == "pharmacy_app"
    assert admin["USER"] == "pharmacy_owner"
    assert default["USER"] != admin["USER"]

    offenders = []
    for path in _runtime_files():
        content = path.read_text(encoding="utf-8")
        if any(pattern in content for pattern in ADMIN_ALIAS_PATTERNS):
            offenders.append(str(path.relative_to(BACKEND_DIR)))
    assert offenders == [], (
        "runtime modules use the admin alias; only migrations, management commands, the loader and "
        f"the DEBUG admin may use it: {offenders}"
    )


@requires_db
@pytest.mark.django_db
def test_app_role_is_not_table_owner_and_cannot_bypass_rls():
    with connections["default"].cursor() as cursor:
        cursor.execute(
            "SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        )
        current_user, is_superuser, bypasses_rls = cursor.fetchone()
        assert current_user == "pharmacy_app"
        assert is_superuser is False
        assert bypasses_rls is False

        cursor.execute(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' AND tableowner = current_user"
        )
        assert cursor.fetchall() == [], "pharmacy_app owns a table"

        for table in TENANT_TABLES:
            cursor.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = %s::regclass",
                [f"public.{table}"],
            )
            row = cursor.fetchone()
            assert row == (True, True), f"{table} does not have ENABLE + FORCE RLS"


@requires_db
@pytest.mark.django_db
def test_app_grants_match_the_declared_allow_list():
    actual = {}
    for table, privilege in _app_grants():
        actual.setdefault(table, set()).add(privilege)
    expected = {table: set(privileges) for table, privileges in APP_TABLE_GRANTS.items()}
    assert actual == expected

    audit = actual.get("audit_log")
    if audit is not None:
        assert audit <= {"SELECT", "INSERT"}, "audit_log must be append-only for pharmacy_app"


@requires_db
@requires_bootstrap
@pytest.mark.django_db
def test_provisioning_is_idempotent():
    env = _test_environment()
    expected_roles = [
        ("pharmacy_app", True, False, False, False, False),
        ("pharmacy_owner", True, False, False, False, False),
    ]
    expected_grants = sorted(_app_grants())

    for _ in range(2):
        result = _run("scripts/provision_roles.py", env=env)
        assert result.returncode == 0, result.stderr

    assert _role_attributes() == expected_roles
    assert _schema_owner() == "pharmacy_owner"

    for _ in range(2):
        result = _run("manage.py", "grant_app_privileges", env=env)
        assert result.returncode == 0, result.stderr

    assert sorted(_app_grants()) == expected_grants
