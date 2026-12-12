"""Shared fixtures for the P4 Batch 1 tests.

Every helper uses the ``default`` (``pharmacy_app``) connection. Tenant GUCs and the Python context
are set together, so a test cannot accidentally read another chain through the scoped manager.
"""

import uuid
from contextlib import contextmanager

import pytest
from django.db import connection, transaction

from apps.accounts.models import User
from apps.tenancy.context import current_chain_id


@contextmanager
def db_error(error, match):
    """Run the block in a savepoint so the outer test transaction stays usable afterwards."""
    with pytest.raises(error, match=match):
        with transaction.atomic():
            yield


def set_guc(name: str, value) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config(%s, %s, true)", [name, "" if value is None else str(value)]
        )


@contextmanager
def tenant(chain_id=None, user_id=None):
    """Set both the database GUCs and the Python manager context for one block."""
    token = current_chain_id.set(chain_id)
    try:
        set_guc("app.current_chain", chain_id)
        set_guc("app.current_user", user_id)
        yield
    finally:
        current_chain_id.reset(token)
        set_guc("app.current_chain", None)
        set_guc("app.current_user", None)


def create_user(email: str, **kwargs) -> User:
    return User.objects.create_user(email=email, password="p4-batch-1-password", **kwargs)


def create_chain(code: str | None = None, name: str | None = None) -> uuid.UUID:
    from apps.tenancy.models import Chain

    chain_id = uuid.uuid4()
    code = code or f"chain-{chain_id.hex[:8]}"
    with tenant(chain_id=chain_id):
        Chain.objects.create(id=chain_id, code=code, name=name or code)
    return chain_id


def create_branch(chain_id: uuid.UUID, code: str | None = None, name: str | None = None):
    from apps.tenancy.models import Branch

    branch_id = uuid.uuid4()
    with tenant(chain_id=chain_id):
        return Branch.objects.create(
            id=branch_id,
            chain_id=chain_id,
            code=code or f"branch-{branch_id.hex[:8]}",
            name=name or "Branch",
        )


def create_membership(
    chain_id: uuid.UUID,
    user_id: int,
    role: str = "chain_admin",
    branch_id: uuid.UUID | None = None,
    is_active: bool = True,
):
    from apps.accounts.models import Membership

    with tenant(chain_id=chain_id):
        return Membership.objects.create(
            chain_id=chain_id,
            user_id=user_id,
            role=role,
            branch_id=branch_id,
            is_active=is_active,
        )


def create_audit(chain_id: uuid.UUID, actor_id: int, action: str = "membership_create", **extra):
    from apps.audit.models import AuditLog

    with tenant(chain_id=chain_id, user_id=actor_id):
        return AuditLog.objects.create(
            chain_id=chain_id,
            actor_id=actor_id,
            action=action,
            object_type=extra.pop("object_type", "membership"),
            object_id=extra.pop("object_id", str(uuid.uuid4())),
            diff=extra.pop("diff", {}),
            **extra,
        )
