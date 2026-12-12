"""Batch 1 admin lockdown: only the DEBUG-only read-only chain list (ADR-0016 f)."""

import uuid

import pytest
from django.contrib import admin
from django.test import Client
from django.test.utils import override_settings
from django.urls import reverse

from apps.accounts.models import Membership, User
from apps.audit.models import AuditLog
from apps.tenancy.models import Branch, Chain
from tests.p4_batch1_helpers import create_user


def test_admin_registry_has_only_chain_no_user_group_no_tenant_models():
    assert set(admin.site._registry) == {Chain}
    for model in (User, Branch, Membership, AuditLog):
        assert model not in admin.site._registry


@pytest.mark.django_db
def test_admin_is_not_mounted_outside_debug():
    with override_settings(ROOT_URLCONF="tests.urls_no_admin", DEBUG=False):
        response = Client().get("/admin/")

    assert response.status_code == 404


@pytest.mark.django_db(databases=["default", "admin"])
def test_platform_admin_can_list_chains_through_the_admin_path():
    # The admin connection has its own test transaction: create the row through the same alias
    # the changelist reads from. The owner bootstrap policy allows this insert.
    Chain.objects.using("admin").create(
        id=uuid.uuid4(), code="chain-admin-visible", name="Visible chain"
    )
    staff = create_user("platform-admin@example.com", is_staff=True, is_superuser=True)
    client = Client()
    client.force_login(staff)

    with override_settings(ROOT_URLCONF="tests.urls_with_admin", DEBUG=True):
        response = client.get(reverse("admin:tenancy_chain_changelist"))

    assert response.status_code == 200
    assert "chain-admin-visible" in response.content.decode()
