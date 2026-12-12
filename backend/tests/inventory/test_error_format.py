"""One error format for the whole API: ``{"detail": "...", "code": "..."}`` and nothing else."""

import pytest
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions
from rest_framework.test import APIClient

from config.api_errors import MESSAGES, ApiError, error_body, exception_handler

from .helpers import make_runtime, standard_snapshots, write_dataset

pytestmark = pytest.mark.django_db

SECRET = "/very/secret/path/on/the/server.csv"


# ---- the handler, exception by exception ---------------------------------------------------

CASES = [
    (exceptions.NotAuthenticated(SECRET), "not_authenticated"),
    (exceptions.AuthenticationFailed(SECRET), "authentication_failed"),
    (exceptions.PermissionDenied(SECRET), "permission_denied"),
    (exceptions.PermissionDenied("CSRF Failed: CSRF token missing."), "csrf_failed"),
    (exceptions.NotFound(SECRET), "not_found"),
    (exceptions.MethodNotAllowed("POST", SECRET), "method_not_allowed"),
    (exceptions.NotAcceptable(SECRET), "not_acceptable"),
    (exceptions.UnsupportedMediaType("text/x", SECRET), "unsupported_media_type"),
    (exceptions.ParseError(SECRET), "parse_error"),
    (exceptions.Throttled(5, SECRET), "throttled"),
    (exceptions.ValidationError({"field": [SECRET]}), "validation_error"),
    (exceptions.ValidationError([SECRET]), "validation_error"),
    (exceptions.APIException(SECRET), "error"),
    (Http404(SECRET), "not_found"),
    (DjangoPermissionDenied(SECRET), "permission_denied"),
]


@pytest.mark.parametrize("exc, code", CASES, ids=[c for _, c in CASES])
def test_every_drf_error_has_a_stable_code_and_a_fixed_message(exc, code):
    response = exception_handler(exc, {})
    assert response.data == {"detail": MESSAGES[code], "code": code}
    assert SECRET not in str(response.data)


def test_the_handler_keeps_the_status_codes_and_headers_of_drf():
    response = exception_handler(exceptions.MethodNotAllowed("POST"), {})
    assert response.status_code == 405
    throttled = exception_handler(exceptions.Throttled(7), {})
    assert throttled.status_code == 429 and throttled["Retry-After"] == "7"


def test_an_api_error_carries_its_own_code_message_and_status():
    response = exception_handler(ApiError("Look here.", "my_code", status_code=409), {})
    assert response.status_code == 409
    assert response.data == {"detail": "Look here.", "code": "my_code"}


def test_a_non_api_exception_is_left_to_django():
    assert exception_handler(ValueError("boom"), {}) is None


def test_every_code_has_a_message_and_the_message_table_is_the_only_source_of_text():
    for _, code in CASES:
        assert code in MESSAGES
    assert set(error_body("not_found")) == {"detail", "code"}


# ---- through a real request ----------------------------------------------------------------


@pytest.fixture
def api(tmp_path, use_runtime, authed_client):
    use_runtime(make_runtime(write_dataset(tmp_path, standard_snapshots())))
    return authed_client


def test_a_wrong_method_is_a_405_in_the_common_format(api):
    for method in ("post", "put", "patch", "delete"):
        response = getattr(api, method)("/api/v1/branches/")
        assert response.status_code == 405
        assert response.json() == {"detail": "Method not allowed.", "code": "method_not_allowed"}


def test_an_unacceptable_accept_header_is_a_406_in_the_common_format(api):
    response = api.get("/api/v1/branches/", HTTP_ACCEPT="application/xml")
    assert response.status_code == 406
    assert response.json()["code"] == "not_acceptable"


def test_an_unknown_api_url_is_a_json_404(api):
    response = api.get("/api/v1/nothing-here/")
    assert response.status_code == 404
    assert response["Content-Type"].startswith("application/json")
    assert response.json() == {"detail": "Not found.", "code": "not_found"}


def test_an_unknown_url_outside_the_api_keeps_djangos_page(api):
    response = APIClient().get("/nothing-here/")
    assert response.status_code == 404
    assert not response["Content-Type"].startswith("application/json")


def test_an_unauthenticated_request_gets_the_common_format(api):
    response = APIClient().get("/api/v1/products/")
    assert response.status_code == 403
    assert response.json() == {
        "detail": "Authentication credentials were not provided.",
        "code": "not_authenticated",
    }


@pytest.mark.parametrize(
    "params",
    [
        {"foo": "1"},
        {"page": "abc"},
        {"page_size": "9999"},
        {"time": "2027-01-01T00:00:00Z"},
        {"search": "x", "dataset": "defective"},
    ],
)
def test_every_rejection_is_exactly_detail_and_code_without_internals(api, params, tmp_path):
    response = api.get("/api/v1/products/", params)
    assert response.status_code == 400
    assert set(response.json()) == {"detail", "code"}
    assert all(isinstance(v, str) for v in response.json().values())
    text = response.content.decode("utf-8")
    for forbidden in (str(tmp_path), ".csv", "Traceback", "manifest"):
        assert forbidden not in text


def test_handler_500_is_json_under_the_api_and_django_elsewhere(rf):
    from config.api_errors import server_error

    api_response = server_error(rf.get("/api/v1/branches/"))
    assert api_response.status_code == 500
    assert api_response["Content-Type"].startswith("application/json")
    assert api_response.content == b'{"detail": "A server error occurred.", "code": "server_error"}'
    other = server_error(rf.get("/admin/"))
    assert other.status_code == 500 and not other["Content-Type"].startswith("application/json")
