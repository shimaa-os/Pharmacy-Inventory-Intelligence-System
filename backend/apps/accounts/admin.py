"""Keep Django's user and group admin out of the platform admin (ADR-0016 f).

Auth's ``admin.py`` is autodiscovered first (``django.contrib.auth`` precedes ``apps.accounts`` in
``INSTALLED_APPS``), so unregistering here removes what it registered. The default ``auth.User`` is
skipped by ``AdminSite.register`` because ``AUTH_USER_MODEL`` is swapped, so the guard keeps this
module correct whether or not a registration exists. Account changes go through the membership
services and the audit log; nothing may edit ``User`` directly from the admin.
"""

from django.contrib import admin
from django.contrib.auth.models import Group, User

for model in (User, Group):
    if admin.site.is_registered(model):
        admin.site.unregister(model)
