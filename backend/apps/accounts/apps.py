from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"

    def ready(self):
        # The imports register the receivers and the OpenAPI auth scheme; the call is the D3
        # start-up guarantee and must also stop a WSGI/ASGI boot, not only management commands.
        from . import checks, schema, signals  # noqa: F401

        checks.validate_dev_user_chain()
