"""Row-level security for memberships (ADR-0016 d)."""

from django.db import migrations

FORWARD = """
ALTER TABLE membership ENABLE ROW LEVEL SECURITY;
ALTER TABLE membership FORCE ROW LEVEL SECURITY;

CREATE POLICY membership_tenant_isolation ON membership
    FOR ALL
    TO pharmacy_app
    USING (chain_id = nullif(current_setting('app.current_chain', true), '')::uuid)
    WITH CHECK (chain_id = nullif(current_setting('app.current_chain', true), '')::uuid);

CREATE POLICY membership_self_select ON membership
    FOR SELECT
    TO pharmacy_app
    USING (user_id = nullif(current_setting('app.current_user', true), '')::bigint);
"""

REVERSE = """
DROP POLICY IF EXISTS membership_self_select ON membership;
DROP POLICY IF EXISTS membership_tenant_isolation ON membership;
ALTER TABLE membership NO FORCE ROW LEVEL SECURITY;
ALTER TABLE membership DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_membership"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD, reverse_sql=REVERSE),
    ]
