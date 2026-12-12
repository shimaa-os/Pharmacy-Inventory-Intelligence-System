"""Tenant root models and the scoped manager (ADR-0016 d, ADR-0017 a/f)."""

import uuid

from django.db import models

from apps.tenancy.context import current_chain_id


class TenantManager(models.Manager):
    """Default manager that returns only the request's chain.

    ``unscoped()`` is the single escape hatch. An AST test allow-lists its call sites, so a
    forgotten tenant filter is a test failure rather than a silent cross-tenant read.
    """

    def get_queryset(self):
        queryset = super().get_queryset()
        chain_id = current_chain_id.get()
        if chain_id is None:
            return queryset.none()
        return queryset.filter(chain_id=chain_id)

    def unscoped(self):
        return super().get_queryset()


class TenantOwnedModel(models.Model):
    """Base for every table whose rows belong to one chain."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    chain = models.ForeignKey(
        "tenancy.Chain",
        on_delete=models.PROTECT,
        db_column="chain_id",
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()

    class Meta:
        abstract = True


class Chain(models.Model):
    """The tenant root; its public code is the P2 ``chain_id``."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=200)
    is_active = models.BooleanField(default=True)
    settings = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "chain"

    def __str__(self):
        return self.code


class Branch(TenantOwnedModel):
    """A branch inside a chain; its public code is the P2 ``branch_id``."""

    code = models.CharField(max_length=64)
    name = models.CharField(max_length=200)
    city = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "branch"
        constraints = [
            models.UniqueConstraint(fields=["chain", "code"], name="branch_chain_code_unique"),
            # Required by membership's composite (chain_id, branch_id) foreign key.
            models.UniqueConstraint(fields=["chain", "id"], name="branch_chain_id_unique"),
        ]

    def __str__(self):
        return self.code
