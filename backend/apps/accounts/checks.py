"""Start-up checks that must fail closed (ADR-0013 D3 and D7).

Registered from ``AccountsConfig.ready``. They never run for a request: they run with Django's
system checks (``manage.py check``, ``runserver``, most management commands).
"""

from django.conf import settings
from django.core.checks import Error, register

LOMEM_BACKEND = "django.core.cache.backends.locmem.LocMemCache"
DUMMY_BACKEND = "django.core.cache.backends.dummy.DummyCache"


@register()
def check_dev_user_chain(app_configs, **kwargs):
    """When the inventory API is on, the development user must be pinned to that same chain."""
    inventory = settings.INVENTORY
    if inventory is None:
        return []  # the inventory API is off: nothing to compare against
    if not settings.DEV_USER_CHAIN_ID:
        return [
            Error(
                "DEV_USER_CHAIN_ID is required when INVENTORY_DATA_DIR is set.",
                hint="Set DEV_USER_CHAIN_ID to the same chain as INVENTORY_CHAIN_ID, or disable "
                "the inventory API.",
                id="accounts.E001",
            )
        ]
    if settings.DEV_USER_CHAIN_ID != inventory.chain_id:
        return [
            Error(
                "DEV_USER_CHAIN_ID does not match INVENTORY_CHAIN_ID.",
                hint="Use the same chain id for both settings; there is never a fallback.",
                id="accounts.E002",
            )
        ]
    return []


@register()
def check_login_throttle_cache(app_configs, **kwargs):
    """Production must not enforce login limits in a per-process cache (D7)."""
    if settings.DEBUG:
        return []
    backend = settings.CACHES["default"]["BACKEND"]
    if backend in (LOMEM_BACKEND, DUMMY_BACKEND):
        return [
            Error(
                "Login throttling needs a shared cache when DEBUG is false.",
                hint="Set CACHE_URL to a shared cache backend (for example Redis). LocMemCache is "
                "per-process, so the account and IP limits would not hold across workers. Adding "
                "Redis needs the owner's approval.",
                id="accounts.E010",
            )
        ]
    return []
