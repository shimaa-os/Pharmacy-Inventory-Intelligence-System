"""The development branch of ``config.urls``: admin and schema mounted (DEBUG on)."""

from config.urlconf import build_urlpatterns

urlpatterns = build_urlpatterns(debug=True)
