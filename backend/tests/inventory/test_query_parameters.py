"""The query-parameter allow-list (ADR-0013 H7 to H10): every parameter and every case, explicitly.

For each read-only data endpoint:
1. a valid supported parameter still works;
2. each H7 parameter is rejected;
3. an arbitrary unknown parameter (for example ``foo``) is rejected;
4. a misspelled supported parameter is rejected;
plus ``format``, the cross-endpoint cases and the shape of every rejection.
"""

import pytest

from apps.inventory.api.params import SEARCH_MAX_LENGTH, SERVER_CONTROLLED_PARAMETERS
from apps.inventory.api.views import BranchListView, ProductListView, SnapshotListView

from .helpers import make_runtime, standard_snapshots, write_dataset

pytestmark = pytest.mark.django_db

BRANCHES = "/api/v1/branches/"
PRODUCTS = "/api/v1/products/"
SNAPSHOTS = "/api/v1/inventory/snapshots/"

# The approved allow-lists (H9), written out literally so a change here is deliberate.
ALLOWED = {
    BRANCHES: set(),
    PRODUCTS: {"page", "page_size", "search"},
    SNAPSHOTS: {"branch", "page", "page_size"},
}
# a valid value for each supported parameter, per endpoint
VALID = {
    BRANCHES: {},
    PRODUCTS: {"page": "1", "page_size": "2", "search": "alpha"},
    SNAPSHOTS: {"branch": "b1", "page": "1", "page_size": "2"},
}
BASE = {BRANCHES: {}, PRODUCTS: {}, SNAPSHOTS: {"branch": "b1"}}  # a valid request, per endpoint
H7 = ["time", "dataset", "evaluation_time", "reference_time", "mode"]
ENDPOINTS = [BRANCHES, PRODUCTS, SNAPSHOTS]


@pytest.fixture
def api(tmp_path, use_runtime, authed_client):
    use_runtime(make_runtime(write_dataset(tmp_path, standard_snapshots())))
    return authed_client


def assert_unsupported(response, *names):
    assert response.status_code == 400
    data = response.json()
    assert set(data) == {"detail", "code"}
    assert data["code"] == "unsupported_query_parameter"
    for name in names:
        assert f"'{name}'" in data["detail"]


# ---- the lists themselves ------------------------------------------------------------------


def test_the_views_declare_exactly_the_approved_allow_lists():
    assert BranchListView.allowed_query_params == frozenset(ALLOWED[BRANCHES])
    assert ProductListView.allowed_query_params == frozenset(ALLOWED[PRODUCTS])
    assert SnapshotListView.allowed_query_params == frozenset(ALLOWED[SNAPSHOTS])


def test_the_five_server_controlled_parameters_are_exactly_the_h7_list():
    assert list(SERVER_CONTROLLED_PARAMETERS) == H7


@pytest.mark.parametrize("url", ENDPOINTS)
def test_no_h7_parameter_and_not_format_is_on_any_allow_list(url):
    assert not (ALLOWED[url] & (set(H7) | {"format"}))


# ---- case 1: every supported parameter works -----------------------------------------------


@pytest.mark.parametrize("url", ENDPOINTS)
def test_the_endpoint_works_with_no_parameter_or_only_its_required_one(api, url):
    assert api.get(url, BASE[url]).status_code == 200


@pytest.mark.parametrize(
    "url, name",
    [(u, n) for u in ENDPOINTS for n in sorted(ALLOWED[u])],
)
def test_each_supported_parameter_alone_works(api, url, name):
    params = {**BASE[url], name: VALID[url][name]}
    assert api.get(url, params).status_code == 200


@pytest.mark.parametrize("url", ENDPOINTS)
def test_all_supported_parameters_together_work(api, url):
    assert api.get(url, VALID[url]).status_code == 200


# ---- case 2: each H7 parameter is rejected, on each endpoint -------------------------------


@pytest.mark.parametrize("url", ENDPOINTS)
@pytest.mark.parametrize("name", H7)
def test_each_server_controlled_parameter_is_rejected(api, url, name):
    response = api.get(url, {**BASE[url], name: "2030-01-01T00:00:00Z"})
    assert_unsupported(response, name)


@pytest.mark.parametrize("url", ENDPOINTS)
@pytest.mark.parametrize("name", H7)
def test_a_rejected_server_parameter_changes_nothing_on_the_server(api, url, name):
    before = api.get(url, BASE[url]).json()
    api.get(url, {**BASE[url], name: "defective"})
    assert api.get(url, BASE[url]).json() == before


def test_the_client_cannot_move_the_evaluation_time_or_pick_the_dataset(api):
    plain = api.get(SNAPSHOTS, {"branch": "b1"}).json()
    for name in ("time", "evaluation_time", "reference_time"):
        assert api.get(SNAPSHOTS, {"branch": "b1", name: "2027-01-01T00:00:00Z"}).status_code == 400
    for name, value in (("dataset", "defective"), ("mode", "system")):
        assert api.get(SNAPSHOTS, {"branch": "b1", name: value}).status_code == 400
    assert api.get(SNAPSHOTS, {"branch": "b1"}).json() == plain


# ---- format --------------------------------------------------------------------------------


def test_url_format_override_is_switched_off_in_the_settings():
    from django.conf import settings

    assert settings.REST_FRAMEWORK["URL_FORMAT_OVERRIDE"] is None


@pytest.mark.parametrize("url", ENDPOINTS)
@pytest.mark.parametrize("value", ["json", "api", "xml", "csv", ""])
def test_format_is_rejected_with_400_not_consumed_by_drf(api, url, value):
    assert_unsupported(api.get(url, {**BASE[url], "format": value}), "format")


# ---- case 3: an arbitrary unknown parameter ------------------------------------------------


@pytest.mark.parametrize("url", ENDPOINTS)
@pytest.mark.parametrize(
    "name", ["foo", "x", "q", "limit", "offset", "ordering", "sort", "id", "chain_id"]
)
def test_an_arbitrary_unknown_parameter_is_rejected(api, url, name):
    assert_unsupported(api.get(url, {**BASE[url], name: "1"}), name)


# ---- case 4: a misspelled supported parameter ----------------------------------------------


@pytest.mark.parametrize(
    "url, name",
    [
        (PRODUCTS, "serach"),
        (PRODUCTS, "searc"),
        (PRODUCTS, "Search"),
        (PRODUCTS, "pagee"),
        (PRODUCTS, "page_sise"),
        (PRODUCTS, "pagesize"),
        (PRODUCTS, "page-size"),
        (SNAPSHOTS, "brnach"),
        (SNAPSHOTS, "Branch"),
        (SNAPSHOTS, "branch_id"),
        (SNAPSHOTS, "branches"),
        (SNAPSHOTS, "pge"),
        (SNAPSHOTS, "Page"),
    ],
)
def test_a_misspelled_supported_parameter_is_rejected_not_silently_dropped(api, url, name):
    assert_unsupported(api.get(url, {**BASE[url], name: "1"}), name)


def test_a_misspelled_branch_does_not_even_reach_the_missing_branch_error(api):
    """The allow-list runs first: ``brnach`` is unsupported, not 'branch is missing'."""
    response = api.get(SNAPSHOTS, {"brnach": "b1"})
    assert response.json()["code"] == "unsupported_query_parameter"


# ---- an allowed parameter with an out-of-range value: the ``search`` cap (F5) ---------------


def test_a_search_of_exactly_the_maximum_length_is_accepted(api):
    response = api.get(PRODUCTS, {"search": "a" * SEARCH_MAX_LENGTH})
    assert response.status_code == 200


@pytest.mark.parametrize("extra", [1, 1000])
def test_a_search_longer_than_the_maximum_is_rejected_with_400(api, extra):
    response = api.get(PRODUCTS, {"search": "a" * (SEARCH_MAX_LENGTH + extra)})
    assert response.status_code == 400
    data = response.json()
    assert set(data) == {"detail", "code"}
    assert data["code"] == "invalid_query_parameter"
    assert "'search'" in data["detail"]


def test_a_rejected_search_returns_no_results_and_leaks_nothing(api):
    text = api.get(PRODUCTS, {"search": "z" * (SEARCH_MAX_LENGTH + 1)}).content.decode("utf-8")
    assert "results" not in text and ".csv" not in text and "Traceback" not in text


# ---- a parameter allowed on one endpoint is not allowed on another -------------------------


@pytest.mark.parametrize(
    "url, name",
    [
        (BRANCHES, "page"),
        (BRANCHES, "page_size"),
        (BRANCHES, "search"),
        (BRANCHES, "branch"),
        (PRODUCTS, "branch"),
        (SNAPSHOTS, "search"),
    ],
)
def test_a_parameter_that_another_endpoint_allows_is_rejected_here(api, url, name):
    assert_unsupported(
        api.get(
            url,
            {**BASE[url], name: VALID[SNAPSHOTS if name == "branch" else PRODUCTS].get(name, "1")},
        ),
        name,
    )


# ---- shape and safety of the rejection -----------------------------------------------------


@pytest.mark.parametrize("url", ENDPOINTS)
def test_one_bad_parameter_rejects_the_whole_request_even_next_to_valid_ones(api, url):
    assert_unsupported(api.get(url, {**VALID[url], "foo": "1"}), "foo")


def test_several_bad_parameters_are_all_named(api):
    data = api.get(PRODUCTS, {"foo": "1", "bar": "2", "time": "3"}).json()
    assert data["code"] == "unsupported_query_parameter"
    assert "'bar'" in data["detail"] and "'foo'" in data["detail"] and "'time'" in data["detail"]


def test_an_echoed_parameter_name_is_short_and_printable(api):
    long_name = "x" * 100
    data = api.get(PRODUCTS, {long_name: "1", "bad\x07name": "1"}).json()
    assert "..." in data["detail"]
    assert long_name not in data["detail"]
    assert "\x07" not in data["detail"] and "badname" in data["detail"]


@pytest.mark.parametrize("url", ENDPOINTS)
def test_the_rejection_body_has_no_internal_detail(api, url, tmp_path):
    text = api.get(url, {**BASE[url], "dataset": "defective"}).content.decode("utf-8")
    for forbidden in (
        str(tmp_path),
        ".csv",
        "Traceback",
        "manifest",
        "INVENTORY",
        "settings",
        "Error:",
    ):
        assert forbidden not in text
