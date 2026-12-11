"""The three read-only endpoints: contents, scope, ordering, pagination and authentication.

Database-backed only for the request transaction: the user is never saved and the runtime is put in
place explicitly (not through the environment), so the endpoints' data path is still exercised in CI
(ADR-0013 owner decision 4). ``TenantContextMiddleware`` still opens a transaction per request.
"""

from urllib.parse import urlsplit

import pytest
from rest_framework.test import APIClient

from apps.inventory.api.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from apps.inventory.config import InventoryConfig

from .helpers import make_runtime, snapshot, standard_snapshots, write_csv, write_dataset

pytestmark = pytest.mark.django_db

BRANCHES = "/api/v1/branches/"
PRODUCTS = "/api/v1/products/"
SNAPSHOTS = "/api/v1/inventory/snapshots/"
ENVELOPE = {"count", "next", "previous", "results"}


@pytest.fixture
def api(tmp_path, use_runtime, authed_client):
    """A client against the hand-made dataset, chain ``c1`` (demo mode, fixed evaluation time)."""
    root = write_dataset(tmp_path, standard_snapshots())
    use_runtime(make_runtime(root))
    return authed_client


def body(response):
    return response.json()


# ---- branches ------------------------------------------------------------------------------


def test_branches_lists_only_the_configured_chain_in_id_order(api):
    response = api.get(BRANCHES)
    assert response.status_code == 200
    data = body(response)
    assert set(data) == ENVELOPE
    assert data["count"] == 3 and data["next"] is None and data["previous"] is None
    assert data["results"] == [
        {"branch_id": "b1", "name": "Branch One"},
        {"branch_id": "b2", "name": "Branch Two"},
        {"branch_id": "b4", "name": "Branch Four"},
    ]


def test_another_chain_is_invisible_when_it_is_the_configured_one(
    tmp_path, use_runtime, authed_client
):
    use_runtime(make_runtime(write_dataset(tmp_path, standard_snapshots()), chain="c2"))
    assert [b["branch_id"] for b in body(authed_client.get(BRANCHES))["results"]] == ["b3"]
    assert [p["product_id"] for p in body(authed_client.get(PRODUCTS))["results"]] == ["p9"]
    # a branch of the other chain behaves like any unknown branch
    assert authed_client.get(SNAPSHOTS, {"branch": "b1"}).status_code == 400


# ---- products ------------------------------------------------------------------------------


def test_products_lists_only_the_configured_chain_in_id_order_with_exact_fields(api):
    response = api.get(PRODUCTS)
    assert response.status_code == 200
    data = body(response)
    assert set(data) == ENVELOPE and data["count"] == 3
    assert [p["product_id"] for p in data["results"]] == ["p1", "p2", "p3"]
    assert set(data["results"][0]) == {"product_id", "name", "dosage_form", "route"}
    assert data["results"][0] == {
        "product_id": "p1",
        "name": "Alpha Syrup",
        "dosage_form": "syrup",
        "route": "oral",
    }


@pytest.mark.parametrize(
    "search, expected",
    [
        ("alpha", ["p1"]),
        ("ZETA", ["p3"]),
        ("a", ["p1", "p2", "p3"]),
        ("nothing", []),
        ("", ["p1", "p2", "p3"]),
    ],
)
def test_product_search_filters_by_name(api, search, expected):
    data = body(api.get(PRODUCTS, {"search": search}))
    assert [p["product_id"] for p in data["results"]] == expected
    assert data["count"] == len(expected)


# ---- snapshots -----------------------------------------------------------------------------


def test_snapshots_of_a_branch_come_in_product_id_order_with_exact_fields(api):
    response = api.get(SNAPSHOTS, {"branch": "b1"})
    assert response.status_code == 200
    data = body(response)
    assert set(data) == ENVELOPE and data["count"] == 3
    assert [r["product_id"] for r in data["results"]] == ["p1", "p2", "p3"]
    first = data["results"][0]
    assert set(first) == {"product_id", "product_name", "quantity", "as_of", "freshness", "issue"}
    assert first == {
        "product_id": "p1",
        "product_name": "Alpha Syrup",
        "quantity": 5,
        "as_of": "2026-04-30T20:00:00Z",
        "freshness": "fresh",
        "issue": None,
    }


def test_snapshots_need_a_branch(api):
    response = api.get(SNAPSHOTS)
    assert response.status_code == 400
    assert body(response)["code"] == "missing_query_parameter"
    assert "'branch'" in body(response)["detail"]


@pytest.mark.parametrize("branch", ["", "nope", "B1", "b3", " b1"])
def test_snapshots_of_an_empty_unknown_or_foreign_branch_are_an_invalid_value(api, branch):
    response = api.get(SNAPSHOTS, {"branch": branch})
    assert response.status_code == 400
    assert body(response)["code"] == "invalid_query_parameter"


def test_chain_id_is_never_exposed_anywhere(api):
    for url, params in ((BRANCHES, {}), (PRODUCTS, {}), (SNAPSHOTS, {"branch": "b1"})):
        text = api.get(url, params).content.decode("utf-8")
        assert "chain" not in text.lower()


def test_the_response_is_json_only(api):
    response = api.get(BRANCHES)
    assert response["Content-Type"].startswith("application/json")


# ---- pagination ----------------------------------------------------------------------------


@pytest.fixture
def many(tmp_path, use_runtime, authed_client):
    """120 products and 120 snapshots in one branch: enough to see the default and the maximum."""
    products = [
        {
            "product_id": f"p{n:03d}",
            "chain_id": "c1",
            "name": f"Product {n:03d}",
            "dosage_form": "tablet",
            "route": "oral",
        }
        for n in range(1, 121)
    ]
    rows = [snapshot("b1", f"p{n:03d}", "2026-04-30T20:00:00Z") for n in range(1, 121)]
    root = write_dataset(tmp_path, rows, products=products)
    use_runtime(make_runtime(root))
    return authed_client


def test_the_default_page_size_is_50_and_the_maximum_is_200():
    assert (DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE) == (50, 200)


@pytest.mark.parametrize("url, params", [(PRODUCTS, {}), (SNAPSHOTS, {"branch": "b1"})])
def test_a_list_is_paginated_by_default_50_per_page(many, url, params):
    first = body(many.get(url, params))
    assert first["count"] == 120 and len(first["results"]) == 50
    assert first["previous"] is None and first["next"] is not None
    last = body(many.get(url, {**params, "page": 3}))
    assert len(last["results"]) == 20 and last["next"] is None and last["previous"] is not None


@pytest.mark.parametrize("url, params", [(PRODUCTS, {}), (SNAPSHOTS, {"branch": "b1"})])
def test_the_pagination_links_stay_on_the_same_origin(many, url, params):
    """The browser must reach the page through the Next.js proxy, never the internal API origin."""
    first = body(many.get(url, params))
    second = body(many.get(url, {**params, "page": 2}))
    for link in (first["next"], second["previous"], second["next"]):
        assert link is not None
        parts = urlsplit(link)
        assert parts.scheme == "" and parts.netloc == ""
        assert link.startswith("/api/v1/")


@pytest.mark.parametrize("url, params", [(PRODUCTS, {}), (SNAPSHOTS, {"branch": "b1"})])
def test_page_size_changes_the_page_and_stays_in_id_order(many, url, params):
    ids = []
    page = 1
    while True:
        data = body(many.get(url, {**params, "page_size": 7, "page": page}))
        ids += [r["product_id"] for r in data["results"]]
        if data["next"] is None:
            break
        page += 1
    assert ids == [f"p{n:03d}" for n in range(1, 121)]
    assert page == 18  # 120 items, 7 per page


@pytest.mark.parametrize("url, params", [(PRODUCTS, {}), (SNAPSHOTS, {"branch": "b1"})])
def test_the_maximum_page_size_is_accepted_and_one_more_is_not(many, url, params):
    assert len(body(many.get(url, {**params, "page_size": 200}))["results"]) == 120
    over = many.get(url, {**params, "page_size": 201})
    assert over.status_code == 400 and body(over)["code"] == "invalid_query_parameter"


@pytest.mark.parametrize("value", ["0", "-1", "abc", "", "1.5", "+5", " 5", "0x10", "٣"])
@pytest.mark.parametrize("name", ["page", "page_size"])
def test_an_invalid_page_or_page_size_is_a_400_not_a_silent_fallback(many, name, value):
    response = many.get(PRODUCTS, {name: value})
    assert response.status_code == 400
    assert body(response) == {
        "detail": f"Query parameter '{name}' has an invalid value.",
        "code": "invalid_query_parameter",
    }


def test_a_page_beyond_the_available_range_is_a_400_not_a_404(many):
    assert many.get(PRODUCTS, {"page": 3}).status_code == 200
    response = many.get(PRODUCTS, {"page": 4})
    assert response.status_code == 400
    assert body(response)["code"] == "invalid_query_parameter"
    assert many.get(PRODUCTS, {"page": 999999}).status_code == 400


def test_the_last_page_shortcut_of_drf_is_not_available(many):
    assert many.get(PRODUCTS, {"page": "last"}).status_code == 400


def test_an_empty_result_is_one_valid_empty_page(api):
    data = body(api.get(PRODUCTS, {"search": "nothing"}))
    assert data == {"count": 0, "next": None, "previous": None, "results": []}
    assert api.get(PRODUCTS, {"search": "nothing", "page": 2}).status_code == 400


# ---- authentication ------------------------------------------------------------------------


@pytest.mark.parametrize("url", [BRANCHES, PRODUCTS, SNAPSHOTS])
def test_an_anonymous_client_is_refused_with_the_common_error_format(api, url):
    response = APIClient().get(url, {"branch": "b1"} if url == SNAPSHOTS else {})
    assert response.status_code == 403
    assert body(response) == {
        "detail": "Authentication credentials were not provided.",
        "code": "not_authenticated",
    }


@pytest.mark.parametrize("url", [BRANCHES, PRODUCTS, SNAPSHOTS])
def test_an_anonymous_client_learns_nothing_about_parameters(api, url):
    """Authentication comes before the parameter check: a bad parameter is still a 403."""
    response = APIClient().get(url, {"time": "2026-01-01T00:00:00Z", "foo": "x"})
    assert response.status_code == 403 and body(response)["code"] == "not_authenticated"


def test_the_default_permission_is_authenticated_users_only():
    from django.conf import settings

    assert settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"] == [
        "rest_framework.permissions.IsAuthenticated"
    ]


# ---- evaluation time: the server decides ---------------------------------------------------


def test_in_demo_mode_the_system_clock_is_never_read(api, monkeypatch):
    from apps.inventory.api import clock

    def boom():
        raise AssertionError("the system clock must not be read in demo mode")

    monkeypatch.setattr(clock, "system_now", boom)
    assert api.get(SNAPSHOTS, {"branch": "b1"}).status_code == 200


def test_in_normal_mode_the_system_clock_decides_and_the_demo_constant_is_not_used(
    tmp_path, use_runtime, authed_client, monkeypatch
):
    from datetime import UTC, datetime

    from apps.inventory.api import clock

    root = write_dataset(tmp_path, standard_snapshots())
    runtime = use_runtime(make_runtime(root, mode="system"))
    assert runtime.config.demo_evaluation_time is None

    def states(now):
        monkeypatch.setattr(clock, "system_now", lambda: now)
        results = body(authed_client.get(SNAPSHOTS, {"branch": "b1"}))["results"]
        return {r["product_id"]: (r["freshness"], r["issue"]) for r in results}

    at_demo_time = states(datetime(2026, 4, 30, 21, 0, tzinfo=UTC))
    assert at_demo_time == {
        "p1": ("fresh", None),
        "p2": ("stale", None),
        "p3": ("unknown", "missing_as_of"),
    }
    much_later = states(datetime(2027, 1, 1, tzinfo=UTC))
    assert much_later["p1"] == ("stale", None)  # the same data, another server time


def test_the_max_age_setting_is_used(tmp_path, use_runtime, authed_client):
    root = write_dataset(tmp_path, standard_snapshots())
    use_runtime(make_runtime(root, max_age_hours=48))
    results = body(authed_client.get(SNAPSHOTS, {"branch": "b1"}))["results"]
    assert {r["product_id"]: r["freshness"] for r in results}["p2"] == "fresh"  # 30 h old


def test_the_dataset_is_loaded_once_not_re_read_per_request(tmp_path, use_runtime, authed_client):
    root = write_dataset(tmp_path, standard_snapshots())
    use_runtime(make_runtime(root))
    before = body(authed_client.get(SNAPSHOTS, {"branch": "b1"}))
    write_csv(root / "inventory_snapshots.csv", ["chain_id"], [])  # break the file afterwards
    assert body(authed_client.get(SNAPSHOTS, {"branch": "b1"})) == before


def test_the_config_object_is_immutable():
    import dataclasses

    assert dataclasses.is_dataclass(InventoryConfig)
    assert InventoryConfig.__dataclass_params__.frozen
