"""Batch 1 schema shape: explicit UUID keys and the planned table names (ADR-0017 a)."""

import uuid

import pytest
from django.db import models

from apps.accounts.models import Membership, User
from apps.audit.models import AuditLog
from apps.tenancy.models import Branch, Chain

TENANT_MODELS = [Chain, Branch, Membership, AuditLog]


@pytest.mark.parametrize("model", TENANT_MODELS)
def test_tenant_models_declare_uuid_primary_keys(model):
    primary_key = model._meta.pk
    assert isinstance(primary_key, models.UUIDField)
    assert primary_key.primary_key is True
    assert primary_key.default is uuid.uuid4


def test_user_keeps_its_bigautofield_primary_key():
    assert isinstance(User._meta.pk, models.BigAutoField)


@pytest.mark.parametrize(
    ("model", "table"),
    [
        (Chain, "chain"),
        (Branch, "branch"),
        (Membership, "membership"),
        (AuditLog, "audit_log"),
    ],
)
def test_tenant_tables_use_the_planned_names(model, table):
    assert model._meta.db_table == table
