"""Declared privileges for the runtime role (ADR-0016 c).

The grant command applies exactly this map and revokes everything else. A new table that the API
needs must be added here in the same batch that creates it, or the grant test fails.

``audit_log`` is append-only: ``SELECT, INSERT`` only. ``chain`` gets ``INSERT`` for the constrained
bootstrap path (the RLS policy still requires ``id = app.current_chain``); the platform commands use
the owner role. Tenant-owned tables are listed in ``TENANT_TABLES`` so the role/RLS test covers
each.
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
    # --- P4 Batch 1 tenant tables -------------------------------------------------------------
    # A chain insert is only possible when the transaction-local setting equals the new id.
    "chain": ("SELECT", "INSERT"),
    "branch": ("SELECT", "INSERT", "UPDATE", "DELETE"),
    "membership": ("SELECT", "INSERT", "UPDATE", "DELETE"),
    "audit_log": ("SELECT", "INSERT"),
}

# Batch 3 appends the catalog/inventory tables. Keeping the list here lets the role test assert
# ENABLE + FORCE RLS for every entry.
TENANT_TABLES: tuple[str, ...] = ("chain", "branch", "membership", "audit_log")
