"""Read-only chain list for the DEBUG-only platform admin (ADR-0016 f).

``Chain`` is the only registered model: user/group CRUD would bypass the membership services and
the audit log, and tenant models must never be reachable from the platform admin. The queryset uses
the ``admin`` alias because the request connection is ``pharmacy_app`` and chain RLS would otherwise
hide every row outside a tenant request.
"""

from django.contrib import admin

from apps.tenancy.models import Chain


class ChainAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active")
    ordering = ("code",)
    search_fields = ("code", "name")

    def get_queryset(self, request):
        return super().get_queryset(request).using("admin")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(Chain, ChainAdmin)
