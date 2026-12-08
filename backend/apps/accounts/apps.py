from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"

    def ready(self):
        # The imports register the receivers, the start-up checks and the OpenAPI auth scheme.
        from . import checks, schema, signals  # noqa: F401
