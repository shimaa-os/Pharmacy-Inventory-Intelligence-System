"""Row-level security for the append-only audit log (ADR-0016 e)."""

from django.db import migrations

FORWARD = """
ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_log FORCE ROW LEVEL SECURITY;

CREATE POLICY audit_log_select_chain_admin ON audit_log
    FOR SELECT
    TO pharmacy_app
    USING (
        chain_id = nullif(current_setting('app.current_chain', true), '')::uuid
        AND EXISTS (
            SELECT 1
            FROM membership m
            WHERE m.chain_id = audit_log.chain_id
              AND m.user_id = nullif(current_setting('app.current_user', true), '')::bigint
              AND m.role = 'chain_admin'
              AND m.is_active
        )
    );

CREATE POLICY audit_log_insert_own_chain ON audit_log
    FOR INSERT
    TO pharmacy_app
    WITH CHECK (
        chain_id = nullif(current_setting('app.current_chain', true), '')::uuid
        AND actor_id = nullif(current_setting('app.current_user', true), '')::bigint
    );
"""

REVERSE = """
DROP POLICY IF EXISTS audit_log_insert_own_chain ON audit_log;
DROP POLICY IF EXISTS audit_log_select_chain_admin ON audit_log;
ALTER TABLE audit_log NO FORCE ROW LEVEL SECURITY;
ALTER TABLE audit_log DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0001_initial"),
        ("accounts", "0003_membership_rls"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD, reverse_sql=REVERSE),
    ]
