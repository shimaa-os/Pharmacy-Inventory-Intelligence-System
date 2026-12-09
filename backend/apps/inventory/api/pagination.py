"""Pagination (ADR-0013 H9, H10): ``page`` and ``page_size``, default 50, maximum 200.

An invalid value is never repaired silently: ``page=abc``, ``page=0``, an empty value, a page
past the end, ``page_size=0``, ``page_size=abc`` and a ``page_size`` above the maximum all return
HTTP 400 in the common error format. DRF's own defaults (a 404 for a bad page, a silent fallback or
clamp for a bad ``page_size``, the ``last`` shortcut) are switched off.
"""

from urllib.parse import urlsplit

from rest_framework.exceptions import NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from .errors import invalid_parameter

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200


def _is_whole_number(raw: str) -> bool:
    return raw.isascii() and raw.isdigit()


class StandardPagination(PageNumberPagination):
    page_size = DEFAULT_PAGE_SIZE
    page_size_query_param = "page_size"
    max_page_size = MAX_PAGE_SIZE
    last_page_strings = ()

    def get_next_link(self):
        return _relative_link(super().get_next_link())

    def get_previous_link(self):
        return _relative_link(super().get_previous_link())

    def get_page_size(self, request):
        raw = request.query_params.get(self.page_size_query_param)
        if raw is None:
            return self.page_size
        if not _is_whole_number(raw) or not 1 <= int(raw) <= self.max_page_size:
            raise invalid_parameter(self.page_size_query_param)
        return int(raw)

    def paginate_queryset(self, queryset, request, view=None):
        self.get_page_size(request)  # validate page_size first; DRF reads it again below
        raw_page = request.query_params.get(self.page_query_param)
        if raw_page is not None and not _is_whole_number(raw_page):
            raise invalid_parameter(self.page_query_param)
        try:
            return super().paginate_queryset(queryset, request, view)
        except NotFound:
            raise invalid_parameter(self.page_query_param) from None


def _relative_link(link: str | None) -> str | None:
    """The browser must call the same-origin Next.js proxy, never the Django origin (ADR-0013 D4.1).

    DRF builds an absolute URI from the request. Its host is the proxy's internal target
    (``api:8000`` in Compose), which a browser cannot reach, so the contract is a path plus query
    string. The OpenAPI schema already documents ``next`` and ``previous`` as ``uri-reference``
    (F6).
    """
    if link is None:
        return None
    parts = urlsplit(link)
    return f"{parts.path}?{parts.query}" if parts.query else parts.path


def single_page(items: list) -> Response:
    """The same envelope as a paginated list, for the list that is never paginated (branches)."""
    return Response({"count": len(items), "next": None, "previous": None, "results": items})
