"""The OpenAPI schema view, mounted only when ``DEBUG`` is true (type generation in batch B)."""

from drf_spectacular.views import SpectacularAPIView

schema_view = SpectacularAPIView.as_view()
