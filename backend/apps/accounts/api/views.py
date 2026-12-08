"""Session authentication endpoints (ADR-0013 D1, D4-D8).

* ``GET  /api/v1/auth/csrf/``   - set the CSRF cookie only (204, no body);
* ``POST /api/v1/auth/login/``  - email + password -> session cookie and ``{id, email}``;
* ``POST /api/v1/auth/logout/`` - flush the session server-side (204);
* ``GET  /api/v1/auth/me/``     - the signed-in user's own id and email.

``login`` and ``logout`` are protected with Django's ``csrf_protect`` because DRF's API views are
CSRF-exempt by default and these endpoints must not be. Every endpoint rejects any query parameter
(D1). ``login`` counts only failed attempts (D7); the absolute session lifetime is enforced by
``apps.accounts.authentication`` (D8).
"""

from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import normalize_email
from config.api_params import QueryParameterAllowListMixin

from .serializers import LoginSerializer, MeSerializer
from .throttling import FailedLoginThrottle

throttle = FailedLoginThrottle()


class CsrfView(QueryParameterAllowListMixin, APIView):
    """GET only: sets the ``csrftoken`` cookie and returns no data (D5)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(operation_id="auth_csrf", responses={204: None})
    def get(self, request):
        get_token(request)  # the middleware writes the cookie on the response
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")
class LoginView(QueryParameterAllowListMixin, APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get_authenticate_header(self, request):
        """Keep ``401`` semantics: DRF downgrades 401 to 403 without a challenge header."""
        return "Session"

    @extend_schema(
        operation_id="auth_login",
        request=LoginSerializer,
        responses={200: MeSerializer},
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = normalize_email(serializer.validated_data["email"])
        password = serializer.validated_data["password"]

        throttle.check(request, email)  # D7: block before doing any password work
        user = authenticate(request=request, username=email, password=password)
        if user is None:
            # Only failures are counted; the response is identical for an unknown email and a
            # wrong password, and ModelBackend has already hashed the dummy password.
            throttle.record_failure(request, email)
            raise AuthenticationFailed()

        throttle.reset_account(email)
        login(request, user)  # rotates the session key and the CSRF token
        return Response(MeSerializer(user).data)


@method_decorator(csrf_protect, name="dispatch")
class LogoutView(QueryParameterAllowListMixin, APIView):
    @extend_schema(operation_id="auth_logout", request=None, responses={204: None})
    def post(self, request):
        logout(request)  # deletes the session row: the cookie cannot be replayed
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(QueryParameterAllowListMixin, APIView):
    @extend_schema(operation_id="auth_me", responses={200: MeSerializer})
    def get(self, request):
        return Response(MeSerializer(request.user).data)
