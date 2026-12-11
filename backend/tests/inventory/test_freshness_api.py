"""Freshness and ``issue`` through the API, on small CSV files written by the test itself.

This proves fresh, stale and unknown, and each ``issue`` value, in P3's own code (adapter, service,
API) independently of the P2 generator (plan section 4.2, tests 3 and 7).
"""

import pytest

from .helpers import make_runtime, standard_snapshots, write_dataset

pytestmark = pytest.mark.django_db

SNAPSHOTS = "/api/v1/inventory/snapshots/"
ISSUES = {"missing_as_of", "invalid_as_of", "future_as_of"}


@pytest.fixture
def api(tmp_path, use_runtime, authed_client):
    use_runtime(make_runtime(write_dataset(tmp_path, standard_snapshots())))
    return authed_client


def by_product(api, branch):
    results = api.get(SNAPSHOTS, {"branch": branch}).json()["results"]
    return {r["product_id"]: r for r in results}


def shown(row):
    return row["freshness"], row["issue"]


def test_fresh_stale_and_unknown_all_come_out_of_the_api(api):
    rows = by_product(api, "b1")
    assert shown(rows["p1"]) == ("fresh", None)
    assert shown(rows["p2"]) == ("stale", None)
    assert shown(rows["p3"]) == ("unknown", "missing_as_of")


def test_a_missing_as_of_is_missing_as_of_and_as_of_is_null(api):
    row = by_product(api, "b1")["p3"]
    assert (row["freshness"], row["issue"], row["as_of"]) == ("unknown", "missing_as_of", None)


def test_a_timezone_naive_as_of_is_invalid_as_of_and_as_of_is_null(api):
    row = by_product(api, "b2")["p1"]
    assert (row["freshness"], row["issue"], row["as_of"]) == ("unknown", "invalid_as_of", None)


def test_an_unparsable_as_of_is_invalid_as_of_and_as_of_is_null(api):
    row = by_product(api, "b2")["p2"]
    assert (row["freshness"], row["issue"], row["as_of"]) == ("unknown", "invalid_as_of", None)


def test_a_valid_future_as_of_is_future_as_of_and_the_timestamp_is_shown(api):
    row = by_product(api, "b2")["p3"]
    assert (row["freshness"], row["issue"]) == ("unknown", "future_as_of")
    assert row["as_of"] == "2026-04-30T22:00:00Z"  # one hour after the evaluation time


def test_exactly_24_hours_is_fresh_and_one_second_more_is_stale(api):
    rows = by_product(api, "b4")
    assert shown(rows["p1"]) == ("fresh", None)
    assert shown(rows["p2"]) == ("stale", None)


def test_every_unknown_has_a_non_null_issue_and_fresh_and_stale_have_null(api):
    seen = set()
    for branch in ("b1", "b2", "b4"):
        for row in by_product(api, branch).values():
            seen.add(row["freshness"])
            if row["freshness"] == "unknown":
                assert row["issue"] in ISSUES
            else:
                assert row["issue"] is None
    assert seen == {"fresh", "stale", "unknown"}


def test_the_three_issue_values_are_each_reached(api):
    issues = {row["issue"] for b in ("b1", "b2", "b4") for row in by_product(api, b).values()} - {
        None
    }
    assert issues == ISSUES


def test_a_wrong_branch_or_another_chain_never_leaks_into_the_result(api):
    assert set(by_product(api, "b1")) == {"p1", "p2", "p3"}
    assert "p9" not in by_product(api, "b1")
