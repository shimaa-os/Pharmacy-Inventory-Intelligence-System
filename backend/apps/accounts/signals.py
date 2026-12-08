"""Signals of the accounts app.

``login_at`` is the absolute session clock of D8. It is stamped once, when the session is created,
and never refreshed, so ``SESSION_SAVE_EVERY_REQUEST`` cannot extend it.
"""

from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.utils import timezone

from .authentication import SESSION_LOGIN_AT


@receiver(user_logged_in, dispatch_uid="accounts.stamp_login_at")
def stamp_login_at(sender, request, user, **kwargs):
    if request is not None:
        request.session[SESSION_LOGIN_AT] = timezone.now().isoformat()
