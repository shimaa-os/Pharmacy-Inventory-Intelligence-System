"""Request-wide transaction and tenant GUC (ADR-0016 d).

Batch 0 installs the transaction wrapper and a probe GUC; batch 1 adds the real
``app.current_user``/``app.current_chain`` resolution. The setting is transaction-local
(``set_config(..., true)``) and is also cleared before the transaction closes, so a nested
transaction or a pooled connection cannot observe a previous request.
"""

import uuid

from django.db import connections, transaction

PROBE_GUC = "app.p4_probe"


class TenantContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        with transaction.atomic(using="default"):
            with connections["default"].cursor() as cursor:
                cursor.execute("SELECT set_config(%s, %s, true)", [PROBE_GUC, uuid.uuid4().hex])
            try:
                return self.get_response(request)
            finally:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SELECT set_config(%s, '', true)", [PROBE_GUC])
