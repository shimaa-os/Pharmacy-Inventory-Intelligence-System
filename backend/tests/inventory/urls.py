"""URL configuration of the inventory tests: the API is mounted without the environment switch.

Tests select it with ``settings.ROOT_URLCONF = "tests.inventory.urls"`` and put a runtime in place
explicitly, so the endpoints are exercised in CI whatever the environment says (ADR-0013).
"""

from django.urls import include, path

handler404 = "config.api_errors.not_found"
handler500 = "config.api_errors.server_error"

urlpatterns = [path("api/v1/", include("apps.inventory.api.urls"))]
