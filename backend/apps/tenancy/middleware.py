"""Request-wide transaction and tenant GUC (ADR-0016 d).

The middleware opens the request transaction, sets ``app.current_user`` from the authenticated
session, reads the active memberships (the membership self-select policy allows this before a chain
is known), and sets ``app.current_chain`` only when exactly one chain resolves. The settings are
transaction-local and are also cleared before the transaction closes, so a pooled connection cannot
observe a previous request.

The Batch 0 probe GUC is kept: it is a cheap diagnostic that the request transaction is active, and
the Batch 0 tests still cover its pooled-connection behaviour.
"""

import uuid

from django.db import connections, transaction

from apps.accounts.models import Membership
from apps.tenancy.context import current_chain_id

CURRENT_USER_GUC = "app.current_user"
CURRENT_CHAIN_GUC = "app.current_chain"
PROBE_GUC = "app.p4_probe"


class TenantContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        with transaction.atomic(using="default"):
            connection = connections["default"]
            self._clear(CURRENT_CHAIN_GUC)
            self._clear(CURRENT_USER_GUC)
            self._set(PROBE_GUC, uuid.uuid4().hex)

            user = getattr(request, "user", None)
            chain_id = None
            if user is not None and user.is_authenticated:
                self._set(CURRENT_USER_GUC, user.pk)
                chain_ids = list(
                    Membership.objects.unscoped()
                    .filter(user_id=user.pk, is_active=True)
                    .values_list("chain_id", flat=True)
                    .distinct()
                )
                if len(chain_ids) == 1:
                    chain_id = chain_ids[0]
                    self._set(CURRENT_CHAIN_GUC, chain_id)

            token = current_chain_id.set(chain_id)
            try:
                return self.get_response(request)
            finally:
                current_chain_id.reset(token)
                if not connection.needs_rollback:
                    self._clear(CURRENT_CHAIN_GUC)
                    self._clear(CURRENT_USER_GUC)
                    self._clear(PROBE_GUC)

    @staticmethod
    def _set(name, value):
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT set_config(%s, %s, true)", [name, str(value)])

    @staticmethod
    def _clear(name):
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT set_config(%s, '', true)", [name])
