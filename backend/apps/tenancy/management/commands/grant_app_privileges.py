"""Apply the exact runtime-role grants declared in ``apps.tenancy.grants`` (ADR-0016 c).

Run after migrations with the ``admin`` alias (``pharmacy_owner``). Idempotent: it revokes every
table/schema privilege from the app role, then grants only the allow-list. It never uses ALTER
DEFAULT PRIVILEGES, so a new table needs an explicit entry.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction
from psycopg import sql

from apps.tenancy.grants import APP_TABLE_GRANTS

APP_ROLE = "pharmacy_app"
OWNER_ROLE = "pharmacy_owner"


class Command(BaseCommand):
    help = "Apply the declared per-table grants to pharmacy_app (idempotent)."

    def handle(self, *args, **options):
        with transaction.atomic(using="admin"):
            with connections["admin"].cursor() as cursor:
                cursor.execute("SELECT current_user")
                current_user = cursor.fetchone()[0]
                if current_user != OWNER_ROLE:
                    raise CommandError(
                        f"grant_app_privileges must run as {OWNER_ROLE}, not {current_user!r}; "
                        "check DATABASE_ADMIN_URL."
                    )

                cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                existing = {row[0] for row in cursor.fetchall()}
                missing = sorted(set(APP_TABLE_GRANTS) - existing)
                if missing:
                    raise CommandError(
                        "grant_app_privileges runs after migrations; missing tables: "
                        + ", ".join(missing)
                    )

                cursor.execute(
                    sql.SQL("REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {}").format(
                        sql.Identifier(APP_ROLE)
                    )
                )
                cursor.execute(
                    sql.SQL(
                        "REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {}"
                    ).format(sql.Identifier(APP_ROLE))
                )
                cursor.execute(
                    sql.SQL("REVOKE ALL PRIVILEGES ON SCHEMA public FROM {}").format(
                        sql.Identifier(APP_ROLE)
                    )
                )
                cursor.execute(
                    sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(APP_ROLE))
                )

                for table, privileges in sorted(APP_TABLE_GRANTS.items()):
                    cursor.execute(
                        sql.SQL("GRANT {} ON TABLE {} TO {}").format(
                            sql.SQL(", ").join(sql.SQL(privilege) for privilege in privileges),
                            sql.Identifier(table),
                            sql.Identifier(APP_ROLE),
                        )
                    )

                # BigAutoField inserts (User and Django sessions) need the sequences.
                cursor.execute(
                    sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(
                        sql.Identifier(APP_ROLE)
                    )
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Applied app grants on {len(APP_TABLE_GRANTS)} tables and all sequences."
            )
        )
