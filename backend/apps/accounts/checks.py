"""Start-up guarantees that must fail closed (ADR-0013 D3 and D7).

``validate_dev_user_chain`` is called from ``AccountsConfig.ready``. A real WSGI/ASGI server does
not run Django's system checks, so only a raised ``ImproperlyConfigured`` stops a misconfigured
deployment; ``manage.py check`` merely runs the same function early.

The D7 cache rule stays a system check: the test suite intentionally runs with ``DEBUG=False`` and
the development cache, while deployments run ``manage.py check`` before starting.
"""

from django.conf import settings
from django.core.checks import Error, register
from django.core.exceptions import ImproperlyConfigured

LOMEM_BACKEND = "django.core.cache.backends.locmem.LocMemCache"
DUMMY_BACKEND = "django.core.cache.backends.dummy.DummyCache"


def validate_dev_user_chain() -> None:
    """When the inventory API is on, the development user must be pinned to that same chain."""
    inventory = settings.INVENTORY
    if inventory is None:
        return  # the inventory API is off: nothing to compare against
    if not settings.DEV_USER_CHAIN_ID:
        raise ImproperlyConfigured(
            "DEV_USER_CHAIN_ID is required when INVENTORY_DATA_DIR is set. Set it to the same "
            "chain as INVENTORY_CHAIN_ID, or disable the inventory API."
        )
    if settings.DEV_USER_CHAIN_ID != inventory.chain_id:
        raise ImproperlyConfigured(
            "DEV_USER_CHAIN_ID does not match INVENTORY_CHAIN_ID. Use the same chain id for both "
            "settings; there is never a fallback."
        )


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
