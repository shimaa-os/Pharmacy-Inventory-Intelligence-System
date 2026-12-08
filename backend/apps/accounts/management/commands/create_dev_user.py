"""Create or update the development user (ADR-0013 D2, approved 2026-12-07).

Development and demo only. Refuses to run when ``DEBUG`` is false, reads the password from
``DEV_USER_PASSWORD`` (no default, never printed, never written anywhere) and validates it with
Django's configured validators before saving a hash. Safe to run repeatedly: it updates the user.
"""

import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import prepare_email


class Command(BaseCommand):
    help = "Create or update the development user. Refused when DEBUG is false."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError(
                "create_dev_user is for development only: it refuses to run when DEBUG is false."
            )

        password = os.environ.get("DEV_USER_PASSWORD", "")
        if not password:
            raise CommandError(
                "DEV_USER_PASSWORD is required and has no default. "
                "Set it in your environment or in the git-ignored .env file."
            )

        try:
            email = prepare_email(settings.DEV_USER_EMAIL)
        except (ValueError, ValidationError) as exc:
            raise CommandError("DEV_USER_EMAIL is not a valid email address.") from exc

        user_model = get_user_model()
        user = user_model.objects.filter(email=email).first() or user_model(email=email)
        created = user.pk is None

        try:
            validate_password(password, user=user)
        except ValidationError as exc:
            raise CommandError(
                "DEV_USER_PASSWORD does not pass the password validators: " + " ".join(exc.messages)
            ) from exc

        user.set_password(password)  # stores a hash; the plain password is never persisted
        user.is_active = True
        user.save()

        verb = "created" if created else "updated"
        self.stdout.write(self.style.SUCCESS(f"Development user {email} {verb}."))
