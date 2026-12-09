"""Failed-login throttling (ADR-0013 D7, approved 2026-12-07).

Only **failed** authentications are counted: the counters are bumped after ``authenticate()``
returns ``None``, so a legitimate user who keeps signing in is never slowed down. Two keys can
block a request:

* the account, keyed by a SHA-256 of the normalized email (the raw address never becomes a key);
* the client IP, keyed by ``REMOTE_ADDR``. ``X-Forwarded-For`` is deliberately not read: without a
  configured trusted proxy any client could forge it and bypass the limit.

Both counters expire after ``LOGIN_THROTTLE_WINDOW_SECONDS`` and there is no permanent lockout.

Known limitation: Django's cache API is not transactional. ``get``+``incr`` on a shared backend
can race, so one request beyond a threshold may slip through; with a five-attempt account limit
this does not defeat the protection. ``LocMemCache`` is per-process, which is why production refuses
it (``apps.accounts.checks``).
"""

import hashlib
import math
import time

from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import Throttled

ACCOUNT_PREFIX = "login_fail:account:"
IP_PREFIX = "login_fail:ip:"
RESET_SUFFIX = ":reset_at"


def account_key(email: str) -> str:
    digest = hashlib.sha256(email.encode("utf-8")).hexdigest()
    return f"{ACCOUNT_PREFIX}{digest}"


def client_ip_key(request) -> str:
    """The cache key of the address Django sees. A trusted proxy would be a separate decision."""
    return f"{IP_PREFIX}{request.META.get('REMOTE_ADDR', '')}"


class FailedLoginThrottle:
    def check(self, request, email: str) -> None:
        """Raise ``429`` (DRF's ``Throttled``) when either limit is already reached."""
        waits = [
            self._wait(account_key(email), settings.LOGIN_THROTTLE_ACCOUNT_LIMIT),
            self._wait(client_ip_key(request), settings.LOGIN_THROTTLE_IP_LIMIT),
        ]
        wait = max(waits)
        if wait > 0:
            raise Throttled(wait=wait)

    def record_failure(self, request, email: str) -> None:
        window = settings.LOGIN_THROTTLE_WINDOW_SECONDS
        self._bump(account_key(email), window)
        self._bump(client_ip_key(request), window)

    def reset_account(self, email: str) -> None:
        """A successful login clears the account's failures; the IP counter is deliberately kept."""
        key = account_key(email)
        cache.delete_many([key, f"{key}{RESET_SUFFIX}"])

    def _bump(self, key: str, window: int) -> None:
        reset_at = time.time() + window
        # The reset marker is written once per window; the count and the marker share the TTL.
        cache.add(f"{key}{RESET_SUFFIX}", reset_at, window)
        cache.add(key, 0, window)
        try:
            cache.incr(key)
        except ValueError:  # the key expired between add() and incr()
            cache.set(key, 1, window)

    def _wait(self, key: str, limit: int) -> int:
        if (cache.get(key) or 0) < limit:
            return 0
        reset_at = cache.get(f"{key}{RESET_SUFFIX}")
        if reset_at is None:  # marker evicted but the count survived
            return max(1, settings.LOGIN_THROTTLE_WINDOW_SECONDS)
        return max(1, math.ceil(reset_at - time.time()))
