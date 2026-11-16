import pytest
from django.urls import reverse


@pytest.mark.django_db
def test_health_ok_and_public(client):
    response = client.get(reverse("health"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": True}


def test_other_api_endpoints_deny_by_default():
    from django.conf import settings

    perms = settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]
    assert perms == ["rest_framework.permissions.IsAuthenticated"]
