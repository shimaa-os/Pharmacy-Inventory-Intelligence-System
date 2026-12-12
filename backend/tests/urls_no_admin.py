"""The production branch of ``config.urls``: DEBUG off, so the admin is not mounted."""

from config.urlconf import build_urlpatterns

urlpatterns = build_urlpatterns(debug=False)
