"""Create or refresh the two P4 login roles and the schema owner (ADR-0016 c).

Idempotent and safe to run repeatedly. Run it with a superuser/bootstrap URL; the API never runs it.
Compose runs it once through the ``provision`` service, and CI runs it before migrations.

Inputs (environment):
  DATABASE_BOOTSTRAP_URL  superuser URL used only to create/alter roles and the schema
  DATABASE_URL            pharmacy_app URL; its password is applied to the app role
  DATABASE_ADMIN_URL      pharmacy_owner URL; its password is applied to the owner role

The URLs must be percent-encoded where needed. Passwords are never printed.
"""

import os
from urllib.parse import unquote, urlsplit

import psycopg
from psycopg import sql

OWNER = "pharmacy_owner"
APP = "pharmacy_app"
ROLE_ATTRIBUTES = "LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE"


def _url(name: str) -> tuple[str, str, str]:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"{name} is required")
    parts = urlsplit(value)
    if parts.scheme not in {"postgres", "postgresql"}:
        raise SystemExit(f"{name} must be a postgres:// URL")
    if not parts.username or parts.password is None:
        raise SystemExit(f"{name} must contain a user and a password")
    return unquote(parts.username), unquote(parts.password), parts.path.lstrip("/")


def _statement(role: str, verb: str, password: str) -> sql.Composed:
    return sql.SQL(f"{verb} ROLE {{}} WITH {ROLE_ATTRIBUTES} PASSWORD {{}}").format(
        sql.Identifier(role), sql.Literal(password)
    )


def main() -> None:
    bootstrap_user, _, _ = _url("DATABASE_BOOTSTRAP_URL")
    app_user, app_password, _ = _url("DATABASE_URL")
    owner_user, owner_password, database = _url("DATABASE_ADMIN_URL")
    if app_user != APP:
        raise SystemExit(f"DATABASE_URL must use the {APP} role, not {app_user!r}")
    if owner_user != OWNER:
        raise SystemExit(f"DATABASE_ADMIN_URL must use the {OWNER} role, not {owner_user!r}")
    if not database:
        raise SystemExit("DATABASE_ADMIN_URL must name a database")

    with psycopg.connect(os.environ["DATABASE_BOOTSTRAP_URL"], autocommit=True) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
            row = cursor.fetchone()
            if row is None or row[0] is not True:
                raise SystemExit(f"{bootstrap_user!r} is not a superuser; use the bootstrap role")

            for role, password in ((OWNER, owner_password), (APP, app_password)):
                cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [role])
                if cursor.fetchone() is None:
                    cursor.execute(_statement(role, "CREATE", password))
                else:
                    cursor.execute(_statement(role, "ALTER", password))

            cursor.execute(sql.SQL("ALTER SCHEMA public OWNER TO {}").format(sql.Identifier(OWNER)))
            cursor.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(
                    sql.Identifier(database), sql.Identifier(OWNER), sql.Identifier(APP)
                )
            )
            cursor.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
            cursor.execute(
                sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(sql.Identifier(OWNER))
            )
            cursor.execute(
                sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(APP))
            )

    print(f"Provisioned {OWNER} and {APP}; {OWNER} owns schema public in {database}.")


if __name__ == "__main__":
    main()
