"""Prepare the disposable pytest database without giving either provisioned role CREATEDB.

ADR-0016 c gives both ``pharmacy_owner`` and ``pharmacy_app`` ``NOCREATEDB``, while pytest-django
creates and migrates its test database through the ``default`` alias. This script uses the bootstrap
superuser to create ``test_<name>`` owned by the owner, then runs migrations and the grant command
through the owner. pytest then reuses it with ``--reuse-db`` and ``TEST["MIGRATE"] = False``.

Usage (from backend/, after provision_roles.py):
  uv run python scripts/test_db.py            # create if missing, migrate, grant
  uv run python scripts/test_db.py --drop     # drop the disposable database
"""

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
from psycopg import sql

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _url(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"{name} is required")
    return value


def _with_database(url: str, database: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{database}"))


def _bootstrap_connection_url() -> str:
    return _with_database(_url("DATABASE_BOOTSTRAP_URL"), "postgres")


def _test_name() -> str:
    admin = urlsplit(_url("DATABASE_ADMIN_URL"))
    default = os.environ.get("TEST_DATABASE_NAME") or f"test_{admin.path.lstrip('/')}"
    if not default.startswith("test_"):
        raise SystemExit(
            f"refusing a test database name that does not start with test_: {default!r}"
        )
    return default


def _run_manage(*arguments: str, database_url: str, admin_url: str) -> None:
    env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "DATABASE_ADMIN_URL": admin_url,
    }
    subprocess.run(
        [sys.executable, "manage.py", *arguments],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
    )


def drop(name: str) -> None:
    with psycopg.connect(_bootstrap_connection_url(), autocommit=True) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name])
            if cursor.fetchone() is not None:
                cursor.execute(
                    sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
                )
                print(f"Dropped disposable test database {name}.")
            else:
                print(f"Disposable test database {name} does not exist.")


def prepare(name: str) -> None:
    with psycopg.connect(_bootstrap_connection_url(), autocommit=True) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name])
            if cursor.fetchone() is None:
                cursor.execute(
                    sql.SQL("CREATE DATABASE {} OWNER {}").format(
                        sql.Identifier(name), sql.Identifier("pharmacy_owner")
                    )
                )
                print(f"Created disposable test database {name} owned by pharmacy_owner.")
            else:
                print(f"Reusing disposable test database {name}.")

    app_url = _with_database(_url("DATABASE_URL"), name)
    admin_url = _with_database(_url("DATABASE_ADMIN_URL"), name)
    _run_manage(
        "migrate", "--database=admin", "--noinput", database_url=app_url, admin_url=admin_url
    )
    _run_manage("grant_app_privileges", database_url=app_url, admin_url=admin_url)
    print(f"Prepared {name}; pytest reuses it with --reuse-db.")


def main() -> None:
    name = _test_name()
    if "--drop" in sys.argv[1:]:
        drop(name)
    else:
        prepare(name)


if __name__ == "__main__":
    main()
