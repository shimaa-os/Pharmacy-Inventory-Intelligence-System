import logging

from django.db import connection
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

logger = logging.getLogger(__name__)

# Documents the response shape for the OpenAPI schema; it does not change the response.
_HEALTH_RESPONSE = inline_serializer(
    name="Health",
    fields={"status": serializers.CharField(), "database": serializers.BooleanField()},
)


@extend_schema(responses={200: _HEALTH_RESPONSE, 503: _HEALTH_RESPONSE})
@api_view(["GET"])
@authentication_classes([])  # public: never inspects Authorization headers or session cookies
@permission_classes([AllowAny])
def health(request):
    """Liveness + database reachability. Exposes no tenant data."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        db_ok = True
    except Exception:
        # The response stays generic (no error details for anonymous callers); the cause is logged.
        logger.exception("Health check: the database is unreachable")
        db_ok = False
    return Response(
        {"status": "ok" if db_ok else "degraded", "database": db_ok},
        status=200 if db_ok else 503,
    )
