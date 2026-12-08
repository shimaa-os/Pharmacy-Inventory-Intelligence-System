"""The inventory query-parameter policy (ADR-0013 H7-H10).

The allow-list mixin and the server-controlled names live in ``config.api_params`` since D1, so the
authentication endpoints reuse the same policy. They are re-exported here for existing imports.
"""

from config.api_params import SERVER_CONTROLLED_PARAMETERS, QueryParameterAllowListMixin

# ``search`` is a case-insensitive substring match on the product name. The cap keeps one request
# bounded; longer input is rejected (HTTP 400) and never silently truncated.
SEARCH_MAX_LENGTH = 100

__all__ = ["SEARCH_MAX_LENGTH", "SERVER_CONTROLLED_PARAMETERS", "QueryParameterAllowListMixin"]
