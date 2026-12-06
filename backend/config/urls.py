from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from config.health import health

# JSON errors under /api/ (the common error format); Django's pages elsewhere.
handler404 = "config.api_errors.not_found"
handler500 = "config.api_errors.server_error"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health/", health, name="health"),
]

# The read-only inventory API exists only when it is enabled (INVENTORY_DATA_DIR is set).
if settings.INVENTORY is not None:
    urlpatterns.append(path("api/v1/", include("apps.inventory.api.urls")))
