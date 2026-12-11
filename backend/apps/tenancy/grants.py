"""Declared privileges for the runtime role (ADR-0016 c).

The grant command applies exactly this map and revokes everything else. A new table that the API
needs must be added here in the same batch that creates it, or the grant test fails.

``audit_log`` is not created yet (batch 1); when it is, it gets ``SELECT, INSERT`` only.
Tenant-owned tables are listed in ``TENANT_TABLES`` so the role/RLS test covers each new one.
"""

APP_TABLE_GRANTS: dict[str, tuple[str, ...]] = {
    # Django session auth and the custom user with its M2M permission tables. Users are never
    # deleted, so the app does not receive DELETE on accounts_user.
    "accounts_user": ("SELECT", "INSERT", "UPDATE"),
    "accounts_user_groups": ("SELECT", "INSERT", "DELETE"),
    "accounts_user_user_permissions": ("SELECT", "INSERT", "DELETE"),
    "auth_group": ("SELECT",),
    "auth_group_permissions": ("SELECT",),
    "auth_permission": ("SELECT",),
    "django_content_type": ("SELECT",),
    # ``runserver`` checks for unapplied migrations before serving; the API container uses it.
    # The runtime role reads the recorder but never writes it (migrations run as the owner).
    "django_migrations": ("SELECT",),
    "django_session": ("SELECT", "INSERT", "UPDATE", "DELETE"),
}

# Batch 1 appends chain, branch, membership and audit_log; batch 3 appends the catalog/inventory
# tables. Keeping the list here lets the role test assert ENABLE + FORCE RLS for every entry.
TENANT_TABLES: tuple[str, ...] = ()
