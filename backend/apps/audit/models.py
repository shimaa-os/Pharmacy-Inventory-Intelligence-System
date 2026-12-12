"""Append-only audit rows (ADR-0016 e, ADR-0015 c)."""

import uuid

from django.conf import settings
from django.db import models

from apps.tenancy.models import TenantManager

# The database CHECK allow-list. A new action needs a migration, not a free-text value.
AUDIT_ACTIONS = (
    "membership_create",
    "membership_change",
    "membership_deactivate",
    "alternative_approve",
    "alternative_reject",
    "threshold_change",
    "stock_record",
    "stock_adjust",
    "chain_create",
    "chain_admin_bootstrap",
    "break_glass",
    "seed_load",
)


class AuditLog(models.Model):
    """One audited action; the app can INSERT and SELECT, never UPDATE or DELETE."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    chain = models.ForeignKey(
        "tenancy.Chain",
        on_delete=models.PROTECT,
        db_column="chain_id",
        related_name="+",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    action = models.CharField(max_length=64)
    object_type = models.CharField(max_length=64)
    # Public codes are strings and internal ids can be UUIDs or bigints; store the id as text.
    object_id = models.CharField(max_length=64)
    at = models.DateTimeField(auto_now_add=True)
    diff = models.JSONField(default=dict, blank=True)

    objects = TenantManager()

    class Meta:
        db_table = "audit_log"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(action__in=AUDIT_ACTIONS),
                name="audit_log_action_allowed",
            ),
        ]

    def __str__(self):
        return f"{self.action}:{self.object_type}:{self.object_id}"
