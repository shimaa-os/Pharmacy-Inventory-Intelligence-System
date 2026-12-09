"""Fixtures of the inventory tests. No database is used anywhere (the user is never saved)."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.inventory import runtime as runtime_module


@pytest.fixture(scope="session")
def fixture_dir(tmp_path_factory):
    """The P2 fixture profile (seed 20260401) generated once for the whole session.

    The generator is imported here, in test code only: production code never imports it.
    """
    from apps.datagen.generator.config import fixture_profile
    from apps.datagen.generator.writers import generate_dataset

    out = tmp_path_factory.mktemp("p2-fixture")
    generate_dataset(fixture_profile(), out)
    return out


@pytest.fixture
def use_runtime(monkeypatch, settings):
    """Mount the inventory API and put a runtime in place explicitly (not via the environment)."""
    settings.ROOT_URLCONF = "tests.inventory.urls"

    def activate(runtime):
        monkeypatch.setattr(runtime_module, "_runtime", runtime)
        return runtime

    return activate


@pytest.fixture
def authed_client():
    """A client that is authenticated without a database: the user is never saved."""
    client = APIClient()
    client.force_authenticate(user=User(id=1, email="dev@example.com", is_active=True))
    return client
