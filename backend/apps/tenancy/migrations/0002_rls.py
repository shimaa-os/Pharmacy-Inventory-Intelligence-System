"""Row-level security for the tenant root and branches (ADR-0016 d)."""

from django.db import migrations

FORWARD = """
ALTER TABLE chain ENABLE ROW LEVEL SECURITY;
ALTER TABLE chain FORCE ROW LEVEL SECURITY;

CREATE POLICY chain_tenant_isolation ON chain
    FOR ALL
    TO pharmacy_app
    USING (id = nullif(current_setting('app.current_chain', true), '')::uuid)
    WITH CHECK (id = nullif(current_setting('app.current_chain', true), '')::uuid);

CREATE POLICY chain_owner_bootstrap_select ON chain
    FOR SELECT
    TO pharmacy_owner
    USING (true);

CREATE POLICY chain_owner_bootstrap_insert ON chain
    FOR INSERT
    TO pharmacy_owner
    WITH CHECK (true);

ALTER TABLE branch ENABLE ROW LEVEL SECURITY;
ALTER TABLE branch FORCE ROW LEVEL SECURITY;

CREATE POLICY branch_tenant_isolation ON branch
    FOR ALL
    TO pharmacy_app
    USING (chain_id = nullif(current_setting('app.current_chain', true), '')::uuid)
    WITH CHECK (chain_id = nullif(current_setting('app.current_chain', true), '')::uuid);
"""

REVERSE = """
DROP POLICY IF EXISTS branch_tenant_isolation ON branch;
ALTER TABLE branch NO FORCE ROW LEVEL SECURITY;
ALTER TABLE branch DISABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS chain_owner_bootstrap_insert ON chain;
DROP POLICY IF EXISTS chain_owner_bootstrap_select ON chain;
DROP POLICY IF EXISTS chain_tenant_isolation ON chain;
ALTER TABLE chain NO FORCE ROW LEVEL SECURITY;
ALTER TABLE chain DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("tenancy", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD, reverse_sql=REVERSE),
    ]
