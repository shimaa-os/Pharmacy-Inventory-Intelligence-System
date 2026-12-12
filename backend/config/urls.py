from django.conf import settings

from config.urlconf import build_urlpatterns

# JSON errors under /api/ (the common error format); Django's pages elsewhere.
handler404 = "config.api_errors.not_found"
handler500 = "config.api_errors.server_error"

urlpatterns = build_urlpatterns(debug=settings.DEBUG)
