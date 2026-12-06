"""The three query-parameter errors (ADR-0013 H8 to H10). Messages never show internal details."""

from config.api_errors import ApiError

UNSUPPORTED = "unsupported_query_parameter"
MISSING = "missing_query_parameter"
INVALID = "invalid_query_parameter"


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
