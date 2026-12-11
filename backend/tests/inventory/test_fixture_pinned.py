"""The pinned P2 fixture: the constants against the generator's output, and all three states.

Strategy (ADR-0013 G1, G7, H1; plan section 4.3):

* the profile, the seed, the dataset and the demo time are pinned;
* a precondition check tells a wrong dataset directory apart from a changed generator;
* ``fresh``, ``stale`` and ``unknown`` must each appear at least once on the defective dataset;
* the exact counts are measured results of this seed: they are printed, not asserted;
* if a state is missing the test FAILS (it never skips), and the message names the missing state,
  the pinned profile and seed, and the counts found.

The generator is imported here, in test code only. P2 is not changed to produce any of this.
"""

import csv
import json
from collections import Counter
from datetime import datetime

import pytest

from apps.inventory.config import (
    DEMO_EVALUATION_TIME_DEFAULT,
    FIXTURE_REFERENCE_TIME_DEFAULT,
    load_inventory_config,
)
from apps.inventory.runtime import build_runtime

from .helpers import make_config

pytestmark = pytest.mark.django_db

PINNED_PROFILE = "fixture"
PINNED_SEED = 20260401
STATES = ("fresh", "stale", "unknown")
CHAINS = ("chain-01", "chain-02")


def assert_all_three_states(counts, profile=PINNED_PROFILE, seed=PINNED_SEED):
    """Fail, with the message the owner asked for, when a freshness state is missing."""
    missing = [state for state in STATES if counts.get(state, 0) == 0]
    if missing:
        found = ", ".join(f"{state}={counts.get(state, 0)}" for state in STATES)
        pytest.fail(
            f"the pinned fixture no longer shows the freshness state(s) {', '.join(missing)}: "
            f"profile {profile!r}, seed {seed}, counts found: {found}. "
            "The P2 output changed; P2 is not changed to add rows and a change of the pinned seed "
            "or dataset needs the owner's approval."
        )


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def count_states(fixture_dir, dataset, use_runtime, client):
    """Count the freshness states of a whole dataset by calling the API for every branch."""
    counts = Counter()
    for chain in CHAINS:
        use_runtime(build_runtime(make_config(fixture_dir, chain=chain, dataset=dataset)))
        branches = client.get("/api/v1/branches/").json()["results"]
        assert branches, f"{chain} has no branches"
        for branch in branches:
            response = client.get(
                "/api/v1/inventory/snapshots/", {"branch": branch["branch_id"], "page_size": 200}
            )
            assert response.status_code == 200
            data = response.json()
            assert data["next"] is None  # the fixture fits on one page of 200
            counts.update(row["freshness"] for row in data["results"])
    return counts


# ---- consistency of the constants with the generator (F1, G2) ------------------------------


def test_the_reference_time_constant_is_the_generators_reference_time(fixture_dir):
    from apps.datagen.generator.config import fixture_profile

    assert (
        datetime.fromisoformat(FIXTURE_REFERENCE_TIME_DEFAULT) == fixture_profile().reference_time
    )


def test_the_demo_evaluation_time_constant_is_the_as_of_of_the_clean_snapshots(fixture_dir):
    as_of_values = {row["as_of"] for row in read_csv(fixture_dir / "inventory_snapshots.csv")}
    assert as_of_values == {DEMO_EVALUATION_TIME_DEFAULT}


def test_the_demo_evaluation_time_is_the_end_of_period_end_of_the_fixture_profile(fixture_dir):
    from apps.datagen.generator.config import business_day_end_utc, fixture_profile

    profile = fixture_profile()
    assert datetime.fromisoformat(DEMO_EVALUATION_TIME_DEFAULT) == business_day_end_utc(
        profile.period_end, profile.timezone
    )


def test_the_loader_defaults_in_demo_mode_are_these_constants(fixture_dir):
    config = load_inventory_config(
        {
            "INVENTORY_DATA_DIR": str(fixture_dir),
            "INVENTORY_CHAIN_ID": "chain-01",
            "FRESHNESS_MODE": "demo",
        },
        debug=True,
    )
    assert config.reference_time == datetime.fromisoformat(FIXTURE_REFERENCE_TIME_DEFAULT)
    assert config.demo_evaluation_time == datetime.fromisoformat(DEMO_EVALUATION_TIME_DEFAULT)


# ---- the report of a missing state (H1) ----------------------------------------------------


def test_a_missing_state_fails_with_the_state_the_profile_the_seed_and_the_counts():
    with pytest.raises(pytest.fail.Exception) as error:
        assert_all_three_states({"fresh": 97, "stale": 53}, "fixture", 20260401)
    message = str(error.value)
    assert "unknown" in message and "fixture" in message and "20260401" in message
    assert "fresh=97" in message and "stale=53" in message and "unknown=0" in message


def test_every_missing_state_is_named():
    with pytest.raises(pytest.fail.Exception) as error:
        assert_all_three_states({"fresh": 152})
    message = str(error.value)
    assert "stale, unknown" in message and "fresh=152, stale=0, unknown=0" in message


def test_the_failure_is_a_failure_not_a_skip():
    assert pytest.fail.Exception.__mro__[0].__name__ == "Failed"
    assert not issubclass(pytest.fail.Exception, pytest.skip.Exception)


def test_all_three_states_present_passes():
    assert_all_three_states({"fresh": 1, "stale": 1, "unknown": 1})


# ---- the pinned fixture itself -------------------------------------------------------------


def test_the_precondition_the_directory_is_the_pinned_profile_and_seed(fixture_dir):
    manifest = json.loads((fixture_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["profile"] == PINNED_PROFILE, "wrong dataset directory: not the fixture profile"
    assert manifest["seed"] == PINNED_SEED, "wrong dataset directory: not the pinned seed"


def test_the_defective_dataset_shows_fresh_stale_and_unknown_at_the_demo_time(
    fixture_dir, use_runtime, authed_client
):
    counts = count_states(fixture_dir, "defective", use_runtime, authed_client)
    print(
        f"defective ({PINNED_PROFILE}, seed {PINNED_SEED}): {dict(counts)} (measured, not asserted)"
    )
    assert_all_three_states(counts)


def test_the_clean_dataset_is_served_and_its_counts_are_printed(
    fixture_dir, use_runtime, authed_client
):
    """The clean demo may show only fresh snapshots (G1); nothing is asserted about the counts."""
    counts = count_states(fixture_dir, "clean", use_runtime, authed_client)
    print(f"clean ({PINNED_PROFILE}, seed {PINNED_SEED}): {dict(counts)} (measured, not asserted)")
    assert sum(counts.values()) > 0 and set(counts) <= set(STATES)


def test_every_unknown_of_the_defective_fixture_has_an_issue_and_the_rest_have_none(
    fixture_dir, use_runtime, authed_client
):
    for chain in CHAINS:
        use_runtime(build_runtime(make_config(fixture_dir, chain=chain, dataset="defective")))
        for branch in authed_client.get("/api/v1/branches/").json()["results"]:
            rows = authed_client.get(
                "/api/v1/inventory/snapshots/", {"branch": branch["branch_id"], "page_size": 200}
            ).json()["results"]
            for row in rows:
                if row["freshness"] == "unknown":
                    assert row["issue"] in {"missing_as_of", "invalid_as_of", "future_as_of"}
                else:
                    assert row["issue"] is None


def test_the_fixture_is_reachable_through_the_real_loader_for_both_datasets(fixture_dir):
    for dataset in ("clean", "defective"):
        for chain in CHAINS:
            runtime = build_runtime(make_config(fixture_dir, chain=chain, dataset=dataset))
            assert runtime.dataset.branches and runtime.dataset.products
