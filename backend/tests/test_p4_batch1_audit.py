"""Batch 1 audit table: append-only grants, actor/chain check and the chain_admin reader.

The policy shape is ADR-0016 e.
"""

import os

import pytest
from django.db import ProgrammingError, connection
from django.db.utils import IntegrityError

from apps.audit.models import AuditLog
from tests.p4_batch1_helpers import (
    create_audit,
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


def test_audit_insert_is_least_privilege():
    chain_id = create_chain(code="chain-audit-grants")
    admin_user = create_user("audit-admin@example.com")
    create_membership(chain_id, admin_user.id)
    other_chain = create_chain(code="chain-audit-other")
    other_user = create_user("audit-other@example.com")
    create_membership(other_chain, other_user.id)
    create_audit(chain_id, admin_user.id, action="membership_create")

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT privilege_type
            FROM information_schema.role_table_grants
            WHERE grantee = current_user AND table_schema = 'public' AND table_name = 'audit_log'
            ORDER BY privilege_type
            """
        )
        assert [row[0] for row in cursor.fetchall()] == ["INSERT", "SELECT"]

    with tenant(chain_id=chain_id, user_id=admin_user.id):
        # The row's actor must be the authenticated request user.
        with db_error(ProgrammingError, "row-level security"):
            AuditLog.objects.unscoped().create(
                chain_id=chain_id,
                actor_id=other_user.id,
                action="membership_create",
                object_type="membership",
                object_id="forged-actor",
            )
        # The row must belong to the current chain.
        with db_error(ProgrammingError, "row-level security"):
            AuditLog.objects.unscoped().create(
                chain_id=other_chain,
                actor_id=admin_user.id,
                action="membership_create",
                object_type="membership",
                object_id="forged-chain",
            )
        with db_error(ProgrammingError, "permission denied"):
            AuditLog.objects.unscoped().filter(chain_id=chain_id).update(action="seed_load")
        with db_error(ProgrammingError, "permission denied"):
            AuditLog.objects.unscoped().filter(chain_id=chain_id).delete()


def test_audit_select_is_limited_to_chain_admin():
    chain_id = create_chain(code="chain-audit-read")
    admin_user = create_user("audit-read-admin@example.com")
    create_membership(chain_id, admin_user.id)
    analyst = create_user("audit-read-analyst@example.com")
    create_membership(chain_id, analyst.id, role="analyst")
    inactive_admin = create_user("audit-read-inactive@example.com")
    create_membership(chain_id, inactive_admin.id, is_active=False)
    create_audit(chain_id, admin_user.id, action="membership_create")

    with tenant(chain_id=chain_id, user_id=admin_user.id):
        assert AuditLog.objects.unscoped().count() == 1
    with tenant(chain_id=chain_id, user_id=analyst.id):
        assert AuditLog.objects.unscoped().count() == 0
    with tenant(chain_id=chain_id, user_id=inactive_admin.id):
        assert AuditLog.objects.unscoped().count() == 0


def test_audit_unknown_action_rejected():
    chain_id = create_chain(code="chain-audit-action")
    admin_user = create_user("audit-action-admin@example.com")
    create_membership(chain_id, admin_user.id)

    with tenant(chain_id=chain_id, user_id=admin_user.id):
        with db_error(IntegrityError, "audit_log_action_allowed"):
            AuditLog.objects.unscoped().create(
                chain_id=chain_id,
                actor_id=admin_user.id,
                action="delete_everything",
                object_type="membership",
                object_id="unknown-action",
            )
