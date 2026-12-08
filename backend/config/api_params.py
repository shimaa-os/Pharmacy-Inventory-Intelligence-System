"""The query-parameter policy shared by the data and authentication APIs (ADR-0013 H7-H11, D1).

Every API view declares the query parameters it supports. Any other name is rejected with HTTP 400:
the five server-controlled ones (``time``, ``dataset``, ``evaluation_time``, ``reference_time``,
``mode``), ``format`` (the API is JSON-only), a misspelled supported name and an arbitrary one.
Names are case-sensitive. The check runs after authentication and permission checks, so an anonymous
client learns nothing about the parameters of a protected endpoint.

The module lives in ``config`` (not in the inventory app) so ``apps.accounts`` does not import from
another app; ``apps.inventory.api.params`` and ``apps.inventory.api.errors`` re-export the names.
"""

from config.api_errors import ApiError

SERVER_CONTROLLED_PARAMETERS = ("time", "dataset", "evaluation_time", "reference_time", "mode")

UNSUPPORTED = "unsupported_query_parameter"
MISSING = "missing_query_parameter"
INVALID = "invalid_query_parameter"

__all__ = [
    "INVALID",
    "MISSING",
    "SERVER_CONTROLLED_PARAMETERS",
    "UNSUPPORTED",
    "QueryParameterAllowListMixin",
    "invalid_parameter",
    "missing_parameter",
    "unsupported_parameters",
]


class QueryParameterAllowListMixin:
    allowed_query_params: frozenset[str] = frozenset()

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        unsupported = sorted(set(request.query_params) - self.allowed_query_params)
        if unsupported:
            raise unsupported_parameters(unsupported)


def _shown(name: str) -> str:
    """A client-supplied name, made safe to echo: printable characters only, and short."""
    printable = "".join(ch for ch in name if ch.isprintable())
    return repr(printable[:40] + ("..." if len(printable) > 40 else ""))


def unsupported_parameters(names: list[str]) -> ApiError:
    shown = ", ".join(_shown(n) for n in names[:5])
    if len(names) == 1:
        message = f"Query parameter {shown} is not supported."
    else:
        message = f"Query parameters {shown} are not supported."
    return ApiError(message, UNSUPPORTED)


def missing_parameter(name: str) -> ApiError:
    return ApiError(f"Query parameter {_shown(name)} is required.", MISSING)


def invalid_parameter(name: str) -> ApiError:
    return ApiError(f"Query parameter {_shown(name)} has an invalid value.", INVALID)
