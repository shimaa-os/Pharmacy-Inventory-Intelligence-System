"""A DB probe view used only by the Batch 0 middleware tests."""

from django.db import connection
from django.http import JsonResponse
from django.urls import path


def probe(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting(%s, true)", ["app.p4_probe"])
        value = cursor.fetchone()[0]
    return JsonResponse({"probe": value, "in_atomic": connection.in_atomic_block})


urlpatterns = [path("probe/", probe)]
