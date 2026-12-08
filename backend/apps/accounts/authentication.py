"""Session authentication with the D8 absolute lifetime (approved 2026-12-07).

Django's ``SESSION_COOKIE_AGE`` only limits an *idle* session; a script can keep a session alive
forever. This authenticator bounds a session to ``SESSION_ABSOLUTE_LIFETIME_SECONDS`` from the
moment it was created, independently of the sliding idle clock.

Doing it here (not in middleware) keeps public, unauthenticated endpoints like the health check free
of any session or database access: the check runs only when a request actually authenticates.

``login_at`` is stamped by the ``user_logged_in`` receiver in ``signals.py``, so ``login()``,
``force_login()`` and the Django admin all set it. A session without it is treated as expired
(fail-closed): sessions created before this deploy are signed out once.
"""

from datetime import datetime

from django.conf import settings
from django.utils import timezone
from rest_framework.authentication import SessionAuthentication

SESSION_LOGIN_AT = "login_at"


def parse_login_at(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


class AbsoluteSessionAuthentication(SessionAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)  # also enforces CSRF for unsafe methods
        if result is None:
            return None
        login_at = parse_login_at(request.session.get(SESSION_LOGIN_AT))
        expired = (
            login_at is None
            or (timezone.now() - login_at).total_seconds()
            > settings.SESSION_ABSOLUTE_LIFETIME_SECONDS
        )
        if expired:
            request.session.flush()  # server-side invalidation: the cookie cannot be replayed
            # Imported here: DRF imports this class while its settings load, so importing the
            # project's exception handler (which imports DRF views) at module level is circular.
            from config.api_errors import MESSAGES, ApiError

            raise ApiError(MESSAGES["session_expired"], "session_expired", status_code=401)
        # Slide the idle clock only here: an authenticated request proves activity. Public
        # endpoints never touch the session, so their requests stay database-free.
        request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        return result
