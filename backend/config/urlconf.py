"""Build the root URLconf for one DEBUG value (``config.urls`` uses the real setting)."""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from config.health import health


def build_urlpatterns(*, debug: bool):
    patterns = [
        path("api/v1/health/", health, name="health"),
        # Session authentication is always mounted: it is not inventory-gated.
        path("api/v1/auth/", include("apps.accounts.api.urls")),
    ]

    if debug:
        # The platform admin is a development tool: it reads through the owner alias and must
        # never be reachable from production traffic (ADR-0016 f). Outside DEBUG, /admin/ is 404.
        patterns.insert(0, path("admin/", admin.site.urls))

        # Type generation for the frontend (D4.1 tooling). Development only, not part of the API.
        from config.schema import schema_view

        patterns.append(path("api/schema/", schema_view, name="schema"))

    # The read-only inventory API exists only when it is enabled (INVENTORY_DATA_DIR is set).
    if settings.INVENTORY is not None:
        patterns.append(path("api/v1/", include("apps.inventory.api.urls")))

    return patterns
