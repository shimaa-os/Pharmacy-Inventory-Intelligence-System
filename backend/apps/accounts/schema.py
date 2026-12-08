"""OpenAPI mapping for the custom session authenticator.

drf-spectacular only knows the stock ``SessionAuthentication``; without this extension every view
using the project default would emit "could not resolve authenticator" and ``--fail-on-warn``
would fail the schema gate. The scheme is the same cookie scheme, so the generated schema stays
truthful: the browser authenticates with the session cookie.
"""

from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension


class AbsoluteSessionScheme(OpenApiAuthenticationExtension):
    target_class = "apps.accounts.authentication.AbsoluteSessionAuthentication"
    name = "cookieAuth"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "cookie", "name": settings.SESSION_COOKIE_NAME}
