"""Batch 1: user/chain resolution, the request transaction and connection reuse (ADR-0016 d)."""

import os

import pytest
from django.db import connection
from django.test import RequestFactory

from apps.tenancy.middleware import (
    CURRENT_CHAIN_GUC,
    CURRENT_USER_GUC,
    TenantContextMiddleware,
)
from tests.p4_batch1_helpers import (
    create_branch,
    create_chain,
    create_membership,
    create_user,
)

RUN_DB_TESTS = os.environ.get("RUN_DB_CONSTRAINT_TESTS") == "1"
requires_db = pytest.mark.skipif(
    not RUN_DB_TESTS,
    reason="Needs an ISOLATED PostgreSQL; set RUN_DB_CONSTRAINT_TESTS=1 (never use production).",
)
pytestmark = [pytest.mark.django_db, requires_db]


def setting(name):
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting(%s, true)", [name])
        return cursor.fetchone()[0]


def branch_codes():
    with connection.cursor() as cursor:
        cursor.execute("SELECT code FROM branch ORDER BY code")
        return [row[0] for row in cursor.fetchall()]


def branch_count():
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM branch")
        return cursor.fetchone()[0]


def middleware_for(user):
    request = RequestFactory().get("/")
    request.user = user
    return request


def test_membership_resolution_before_chain_context():
    """The membership query sees app.current_user set and app.current_chain still unset."""
    user = create_user("resolve@example.com")
    chain_id = create_chain(code="chain-resolve")
    create_membership(chain_id, user.id)

    seen = []
    state = {"capturing": False}

    def wrapper(execute, sql, params, many, context):
        if not state["capturing"] and "membership" in sql.lower() and "select" in sql.lower():
            state["capturing"] = True
            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT current_setting('app.current_user', true), "
                        "current_setting('app.current_chain', true)"
                    )
                    seen.append(cursor.fetchone())
            finally:
                state["capturing"] = False
        return execute(sql, params, many, context)

    def responder(request):
        return {
            "user": setting(CURRENT_USER_GUC),
            "chain": setting(CURRENT_CHAIN_GUC),
        }

    middleware = TenantContextMiddleware(responder)
    with connection.execute_wrapper(wrapper):
        result = middleware(middleware_for(user))

    assert seen, "the membership query did not run"
    assert seen[0][0] == str(user.id)
    assert seen[0][1] in (None, "")
    assert result["user"] == str(user.id)
    assert result["chain"] == str(chain_id)
    assert setting(CURRENT_CHAIN_GUC) in (None, "")
    assert setting(CURRENT_USER_GUC) in (None, "")


def test_tenant_set_per_request_transaction():
    user = create_user("transaction@example.com")
    chain_id = create_chain(code="chain-transaction")
    create_membership(chain_id, user.id)

    def responder(request):
        return {
            "in_atomic": connection.in_atomic_block,
            "user": setting(CURRENT_USER_GUC),
            "chain": setting(CURRENT_CHAIN_GUC),
        }

    result = TenantContextMiddleware(responder)(middleware_for(user))

    assert result["in_atomic"] is True
    assert result["user"] == str(user.id)
    assert result["chain"] == str(chain_id)
    assert setting(CURRENT_CHAIN_GUC) in (None, "")


def test_connection_reuse_does_not_leak_chain():
    first_user = create_user("first@example.com")
    first_chain = create_chain(code="chain-first")
    first_branch = create_branch(first_chain, code="branch-first")
    create_membership(first_chain, first_user.id)

    second_user = create_user("second@example.com")
    second_chain = create_chain(code="chain-second")
    second_branch = create_branch(second_chain, code="branch-second")
    create_membership(second_chain, second_user.id)

    def responder(request):
        return {
            "chain": setting(CURRENT_CHAIN_GUC),
            "branches": branch_codes(),
        }

    middleware = TenantContextMiddleware(responder)

    first = middleware(middleware_for(first_user))
    assert first == {"chain": str(first_chain), "branches": [first_branch.code]}
    assert setting(CURRENT_CHAIN_GUC) in (None, "")

    second = middleware(middleware_for(second_user))
    assert second == {"chain": str(second_chain), "branches": [second_branch.code]}
    assert setting(CURRENT_CHAIN_GUC) in (None, "")


def test_staff_without_membership_gets_no_tenant_data():
    user = create_user("staff-no-membership@example.com", is_staff=True)
    chain_id = create_chain(code="chain-unrelated")
    create_branch(chain_id, code="branch-unrelated")

    def responder(request):
        return {
            "chain": setting(CURRENT_CHAIN_GUC),
            "branches": branch_count(),
        }

    result = TenantContextMiddleware(responder)(middleware_for(user))

    assert result["chain"] in (None, "")
    assert result["branches"] == 0
    assert setting(CURRENT_CHAIN_GUC) in (None, "")


def test_multiple_active_chains_set_no_chain():
    user = create_user("two-chains@example.com")
    first = create_chain(code="chain-multi-a")
    second = create_chain(code="chain-multi-b")
    create_membership(first, user.id)
    create_membership(second, user.id)

    def responder(request):
        return setting(CURRENT_CHAIN_GUC)

    assert TenantContextMiddleware(responder)(middleware_for(user)) in (None, "")
