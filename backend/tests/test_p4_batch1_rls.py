"""Batch 1 RLS: zero rows without context, cross-chain hiding and WITH CHECK enforcement.

Every test in this module uses the ``default`` connection, i.e. ``pharmacy_app``. The owner and
superuser never appear here; the database policies are the only thing filtering the rows.
"""

import os
import uuid

import pytest
from django.db import ProgrammingError, connection
from django.db.utils import IntegrityError

from apps.accounts.models import Membership
from apps.audit.models import AuditLog
from apps.tenancy.models import Branch, Chain
from tests.p4_batch1_helpers import (
    create_audit,
    create_branch,
    create_chain,
    create_membership,
    create_user,
    db_error,
    tenant,
)

RUN_DB_TESTS = os.environ.get("RUN_DB_CONSTRAINT_TESTS") == "1"
requires_db = pytest.mark.skipif(
    not RUN_DB_TESTS,
    reason="Needs an ISOLATED PostgreSQL; set RUN_DB_CONSTRAINT_TESTS=1 (never use production).",
)
pytestmark = [pytest.mark.django_db, requires_db]

TENANT_TABLES = ("chain", "branch", "membership", "audit_log")


def test_rls_returns_zero_rows_without_chain_setting():
    chain_id = create_chain(code="chain-zero")
    create_branch(chain_id, code="branch-zero")
    user = create_user("zero@example.com")
    create_membership(chain_id, user.id)
    create_audit(chain_id, user.id)

    with tenant(chain_id=None, user_id=None):
        assert Chain.objects.count() == 0
        assert Branch.objects.unscoped().count() == 0
        assert Membership.objects.unscoped().count() == 0
        assert AuditLog.objects.unscoped().count() == 0


@pytest.mark.parametrize("table", TENANT_TABLES)
def test_every_tenant_table_has_enable_and_force_rls(table):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT relrowsecurity, relforcerowsecurity
            FROM pg_class
            WHERE relnamespace = 'public'::regnamespace AND relname = %s
            """,
            [table],
        )
        enabled, forced = cursor.fetchone()

    assert enabled is True, f"{table} does not ENABLE ROW LEVEL SECURITY"
    assert forced is True, f"{table} does not FORCE ROW LEVEL SECURITY"


def test_rls_hides_other_chain():
    first = create_chain(code="chain-visible")
    first_branch = create_branch(first, code="branch-visible")
    first_admin = create_user("visible-admin@example.com")
    create_membership(first, first_admin.id)
    create_audit(first, first_admin.id, action="membership_create")

    second = create_chain(code="chain-hidden")
    create_branch(second, code="branch-hidden")
    second_admin = create_user("hidden-admin@example.com")
    second_membership = create_membership(second, second_admin.id)
    create_audit(second, second_admin.id, action="membership_change")

    with tenant(chain_id=first, user_id=first_admin.id):
        assert [row.code for row in Chain.objects.all()] == ["chain-visible"]
        assert [row.code for row in Branch.objects.unscoped()] == ["branch-visible"]
        assert second_membership not in Membership.objects.unscoped()
        assert [row.action for row in AuditLog.objects.unscoped()] == ["membership_create"]

    with tenant(chain_id=second, user_id=second_admin.id):
        assert [row.code for row in Chain.objects.all()] == ["chain-hidden"]
        assert [row.code for row in Branch.objects.unscoped()] == ["branch-hidden"]
        assert first_branch not in Branch.objects.unscoped()
        assert [row.action for row in AuditLog.objects.unscoped()] == ["membership_change"]


@pytest.mark.parametrize("table", TENANT_TABLES)
def test_rls_insert_update_delete_with_check(table):
    current = create_chain(code=f"chain-current-{table}")
    current_branch = create_branch(current, code=f"branch-current-{table}")
    actor = create_user(f"actor-{table}@example.com")
    create_membership(current, actor.id)

    other = create_chain(code=f"chain-other-{table}")
    other_branch = create_branch(other, code=f"branch-other-{table}")
    other_user = create_user(f"other-{table}@example.com")
    other_membership = create_membership(other, other_user.id)
    other_audit = create_audit(other, other_user.id, action="membership_change")

    with tenant(chain_id=current, user_id=actor.id):
        if table == "chain":
            with db_error(ProgrammingError, "row-level security"):
                Chain.objects.create(id=uuid.uuid4(), code=f"forged-{table}", name="Forged")
            with db_error(ProgrammingError, "permission denied"):
                Chain.objects.filter(pk=other).update(name="Changed")
            # Django pre-selects the rows to delete; the chain policy hides them, so no DELETE
            # statement is issued. The grant test proves the role has no DELETE privilege at all.
            assert Chain.objects.filter(pk=other).delete()[0] == 0
        elif table == "branch":
            with db_error(ProgrammingError, "row-level security"):
                Branch.objects.unscoped().create(
                    id=uuid.uuid4(), chain_id=other, code=f"forged-{table}", name="Forged"
                )
            assert Branch.objects.unscoped().filter(pk=other_branch.id).update(name="Changed") == 0
            assert Branch.objects.unscoped().filter(pk=other_branch.id).delete()[0] == 0
        elif table == "membership":
            with db_error(ProgrammingError, "row-level security"):
                Membership.objects.unscoped().create(
                    chain_id=other,
                    user_id=create_user(f"forged-{table}@example.com").id,
                    role="chain_admin",
                )
            assert (
                Membership.objects.unscoped().filter(pk=other_membership.id).update(role="analyst")
                == 0
            )
            assert Membership.objects.unscoped().filter(pk=other_membership.id).delete()[0] == 0
        else:
            with db_error(ProgrammingError, "row-level security"):
                AuditLog.objects.unscoped().create(
                    chain_id=other,
                    actor_id=actor.id,
                    action="membership_create",
                    object_type="membership",
                    object_id=str(uuid.uuid4()),
                )
            with db_error(ProgrammingError, "permission denied"):
                AuditLog.objects.unscoped().filter(pk=other_audit.id).update(action="seed_load")
            with db_error(ProgrammingError, "permission denied"):
                AuditLog.objects.unscoped().filter(pk=other_audit.id).delete()

    assert current_branch.chain_id == current


def test_membership_branch_must_belong_to_same_chain():
    current = create_chain(code="chain-fk-current")
    other = create_chain(code="chain-fk-other")
    other_branch = create_branch(other, code="branch-fk-other")
    actor = create_user("fk-actor@example.com")
    create_membership(current, actor.id)
    candidate = create_user("fk-candidate@example.com")

    with tenant(chain_id=current, user_id=actor.id):
        with db_error(IntegrityError, "foreign key"):
            Membership.objects.unscoped().create(
                chain_id=current,
                user_id=candidate.id,
                branch_id=other_branch.id,
                role="branch_manager",
            )


def test_membership_self_policy_is_select_only():
    current = create_chain(code="chain-self-current")
    other = create_chain(code="chain-self-other")
    actor = create_user("self-actor@example.com")
    create_membership(current, actor.id)
    create_membership(other, actor.id, role="analyst")
    candidate = create_user("self-candidate@example.com")

    with tenant(chain_id=current, user_id=actor.id):
        # The self policy lets the actor see their own rows before a chain is known.
        own = Membership.objects.unscoped().filter(user_id=actor.id)
        assert {row.chain_id for row in own} == {current, other}

        # It is FOR SELECT only: its USING expression is never a WITH CHECK.
        with db_error(ProgrammingError, "row-level security"):
            Membership.objects.unscoped().create(
                chain_id=other,
                user_id=candidate.id,
                role="chain_admin",
            )

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT cmd, qual, with_check
            FROM pg_policies
            WHERE schemaname = 'public'
              AND tablename = 'membership'
              AND policyname = 'membership_self_select'
            """
        )
        cmd, qual, with_check = cursor.fetchone()

    assert cmd == "SELECT"
    assert "app.current_user" in qual
    assert with_check is None


def test_rls_policy_expressions_reference_the_settings():
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT tablename, policyname, cmd, qual, with_check
            FROM pg_policies
            WHERE schemaname = 'public'
              AND tablename = ANY(%s)
            ORDER BY tablename, policyname
            """,
            [list(TENANT_TABLES)],
        )
        policies = cursor.fetchall()

    names = {(row[0], row[1]) for row in policies}
    assert ("chain", "chain_tenant_isolation") in names
    assert ("branch", "branch_tenant_isolation") in names
    assert ("membership", "membership_tenant_isolation") in names
    assert ("membership", "membership_self_select") in names
    assert ("audit_log", "audit_log_select_chain_admin") in names
    assert ("audit_log", "audit_log_insert_own_chain") in names

    for table, name, cmd, qual, with_check in policies:
        if table == "chain" and name.startswith("chain_owner_bootstrap"):
            continue
        if cmd in ("ALL", "SELECT", "UPDATE"):
            assert qual is not None and "app.current_" in qual, (
                f"{table}.{name} has no USING tenant expression"
            )
        if cmd in ("ALL", "INSERT", "UPDATE"):
            assert with_check is not None and "app.current_" in with_check, (
                f"{table}.{name} has no WITH CHECK tenant expression"
            )
