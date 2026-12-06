"""The query-parameter allow-list (ADR-0013 H7 to H10).

Every read-only data view declares the parameters it supports. Any other name is rejected with
HTTP 400: the five server-controlled ones (``time``, ``dataset``, ``evaluation_time``,
``reference_time``, ``mode``), ``format`` (the API is JSON-only), a misspelled supported name and an
arbitrary one. Names are case-sensitive. The check runs after authentication and permission checks,
so an anonymous client learns nothing about the parameters.
"""

from .errors import unsupported_parameters

SERVER_CONTROLLED_PARAMETERS = ("time", "dataset", "evaluation_time", "reference_time", "mode")

# ``search`` is a case-insensitive substring match on the product name. The cap keeps one request
# bounded; longer input is rejected (HTTP 400) and never silently truncated.
SEARCH_MAX_LENGTH = 100


class QueryParameterAllowListMixin:
    allowed_query_params: frozenset[str] = frozenset()

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        unsupported = sorted(set(request.query_params) - self.allowed_query_params)
        if unsupported:
            raise unsupported_parameters(unsupported)
