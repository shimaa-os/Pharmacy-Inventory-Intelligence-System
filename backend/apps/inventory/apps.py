from django.apps import AppConfig


class InventoryConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.inventory"

    def ready(self):
        """Validate and load the dataset when the inventory API is enabled (ADR-0013).

        A wrong profile, dataset, chain or file raises ``ImproperlyConfigured``: the process does
        not start. When ``INVENTORY_DATA_DIR`` is not set, nothing is loaded and no URL is mounted.
        """
        from django.conf import settings

        config = getattr(settings, "INVENTORY", None)
        if config is None:
            return
        from .runtime import build_runtime, set_runtime

        set_runtime(build_runtime(config))
