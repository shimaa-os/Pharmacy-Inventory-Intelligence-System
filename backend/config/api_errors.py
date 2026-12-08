"""One error format for the whole API: ``{"detail": "...", "code": "..."}`` (ADR-0013 H8, owner).

* Every error has a stable machine-readable ``code`` and a fixed, human-readable ``detail``.
* The message never contains an exception text, a filesystem path or any internal detail: DRF
  exceptions get a fixed message per code. Only ``ApiError`` carries a message written by the code.
* Paths outside ``/api/`` keep Django's default 404 and 500 pages.
"""

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404, JsonResponse
from django.views import defaults
from django.views.csrf import csrf_failure as django_csrf_failure
from rest_framework import exceptions
from rest_framework.views import exception_handler as drf_exception_handler

API_PREFIX = "/api/"
# DRF's ``SessionAuthentication.enforce_csrf`` raises PermissionDenied("CSRF Failed: <reason>")
CSRF_PREFIX = "CSRF Failed"

# code -> the fixed message shown to the client
MESSAGES = {
    "not_authenticated": "Authentication credentials were not provided.",
    "authentication_failed": "Incorrect authentication credentials.",
    "permission_denied": "You do not have permission to perform this action.",
    "csrf_failed": "CSRF verification failed.",
    "not_found": "Not found.",
    "method_not_allowed": "Method not allowed.",
    "not_acceptable": "The Accept header cannot be satisfied.",
    "unsupported_media_type": "Unsupported media type.",
    "parse_error": "Malformed request.",
    "throttled": "Too many requests.",
    "validation_error": "Invalid request.",
    "session_expired": "Your session has expired. Please sign in again.",
    "error": "An error occurred.",
    "server_error": "A server error occurred.",
}

# DRF exception class -> code; subclasses first, because the first match wins
_CODES = (
    (exceptions.NotAuthenticated, "not_authenticated"),
    (exceptions.AuthenticationFailed, "authentication_failed"),
    (exceptions.PermissionDenied, "permission_denied"),
    (exceptions.NotFound, "not_found"),
    (exceptions.MethodNotAllowed, "method_not_allowed"),
    (exceptions.NotAcceptable, "not_acceptable"),
    (exceptions.UnsupportedMediaType, "unsupported_media_type"),
    (exceptions.ParseError, "parse_error"),
    (exceptions.Throttled, "throttled"),
    (exceptions.ValidationError, "validation_error"),
)


class ApiError(exceptions.APIException):
    """An API error with its own stable code and a message that is safe to show to the client."""

    status_code = 400
    default_code = "error"

    def __init__(self, message: str, code: str, status_code: int | None = None):
        super().__init__(detail=message, code=code)
        self.message = message
        self.code = code
        if status_code is not None:
            self.status_code = status_code


def error_body(code: str, message: str | None = None) -> dict[str, str]:
    return {"detail": message if message is not None else MESSAGES[code], "code": code}


def exception_handler(exc, context):
    """DRF's handler (status codes and headers), then the body is replaced by the common format."""
    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # not an API error: Django's 500 handling applies (see ``server_error``)
    if isinstance(exc, ApiError):
        response.data = error_body(exc.code, exc.message)
        return response
    if isinstance(exc, Http404):
        code = "not_found"
    elif isinstance(exc, DjangoPermissionDenied):
        code = "permission_denied"
    elif isinstance(exc, exceptions.PermissionDenied) and str(exc.detail).startswith(CSRF_PREFIX):
        code = "csrf_failed"  # DRF raises a plain PermissionDenied for a CSRF failure
    else:
        code = next((c for cls, c in _CODES if isinstance(exc, cls)), "error")
    response.data = error_body(code)
    return response


def _is_api_path(request) -> bool:
    return request.path.startswith(API_PREFIX)


def csrf_failure(request, reason=""):
    """``CSRF_FAILURE_VIEW``: the common JSON error under ``/api/``, Django's page elsewhere.

    Needed by the explicitly CSRF-protected auth views: their failure must be
    ``403 {"detail": ..., "code": "csrf_failed"}``, not an HTML page.
    """
    if _is_api_path(request):
        return JsonResponse(error_body("csrf_failed"), status=403)
    return django_csrf_failure(request, reason)


def not_found(request, exception=None):
    """``handler404``: JSON under ``/api/``, Django's page elsewhere."""
    if _is_api_path(request):
        return JsonResponse(error_body("not_found"), status=404)
    return defaults.page_not_found(request, exception)


def server_error(request):
    """``handler500``: JSON under ``/api/``, Django's page elsewhere."""
    if _is_api_path(request):
        return JsonResponse(error_body("server_error"), status=500)
    return defaults.server_error(request)
