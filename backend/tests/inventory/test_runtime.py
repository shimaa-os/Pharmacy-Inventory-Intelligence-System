"""The file repository and the start-up validation of the dataset (ADR-0013 H2, decision 6)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured

from apps.inventory import runtime as runtime_module
from apps.inventory.repository import parse_as_of
from apps.inventory.runtime import build_runtime, get_runtime, set_runtime

from .helpers import (
    SNAPSHOT_COLUMNS,
    iso,
    make_config,
    make_runtime,
    snapshot,
    standard_snapshots,
    write_csv,
    write_dataset,
)

HOUR = timedelta(hours=1)


# ---- the repository -----------------------------------------------------------------------


def test_the_dataset_holds_only_the_configured_chain_sorted_by_id(tmp_path):
    root = write_dataset(tmp_path, standard_snapshots())
    dataset = make_runtime(root, chain="c1").dataset
    assert [b.branch_id for b in dataset.branches] == ["b1", "b2", "b4"]
    assert [p.product_id for p in dataset.products] == ["p1", "p2", "p3"]
    assert set(dataset.snapshots_by_branch) == {"b1", "b2", "b4"}
    assert [s.product_id for s in dataset.snapshots_by_branch["b1"]] == ["p1", "p2", "p3"]
    other = make_runtime(root, chain="c2").dataset
    assert [b.branch_id for b in other.branches] == ["b3"]
    assert [p.product_id for p in other.products] == ["p9"]


def test_product_search_is_case_insensitive_on_the_name(tmp_path):
    dataset = make_runtime(write_dataset(tmp_path, standard_snapshots())).dataset
    assert [p.product_id for p in dataset.search_products("ALPHA")] == ["p1"]
    assert [p.product_id for p in dataset.search_products("a")] == ["p1", "p2", "p3"]
    assert dataset.search_products("nothing") == ()
    assert dataset.search_products(None) == dataset.products == dataset.search_products("")


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("", (None, False)),
        ("   ", (None, False)),
        ("not-a-date", (None, True)),
        ("2026-13-45T99:00:00Z", (None, True)),
        ("2026-04-30T21:00:00Z", (datetime(2026, 4, 30, 21, 0, tzinfo=UTC), False)),
        ("2026-04-30T21:00:00", (datetime(2026, 4, 30, 21, 0), False)),  # naive: the domain decides
    ],
)
def test_parse_as_of(raw, expected):
    assert parse_as_of(raw) == expected


def test_bad_as_of_values_do_not_stop_the_dataset_from_loading(tmp_path):
    root = write_dataset(tmp_path, standard_snapshots())
    rows = {s.product_id: s for s in make_runtime(root).dataset.snapshots_by_branch["b2"]}
    assert rows["p1"].as_of is not None and rows["p1"].as_of.tzinfo is None  # naive
    assert rows["p2"].as_of is None and rows["p2"].as_of_malformed  # malformed
    assert rows["p3"].as_of is not None  # future, but valid


def test_the_defective_dataset_is_read_from_its_own_folder(tmp_path):
    write_dataset(tmp_path, [snapshot("b1", "p1", iso(HOUR))])
    write_dataset(
        tmp_path, [snapshot("b1", "p1", ""), snapshot("b1", "p2", iso(HOUR))], subdir="defective"
    )
    clean = make_runtime(tmp_path, dataset="clean").dataset
    defective = make_runtime(tmp_path, dataset="defective").dataset
    assert len(clean.snapshots_by_branch["b1"]) == 1
    assert len(defective.snapshots_by_branch["b1"]) == 2


# ---- start-up validation: every problem is an ImproperlyConfigured ------------------------


def test_a_missing_directory_stops_start_up(tmp_path):
    config = make_config(tmp_path / "does-not-exist")
    with pytest.raises(ImproperlyConfigured, match="not a directory"):
        build_runtime(config)


def test_a_directory_without_a_manifest_stops_start_up(tmp_path):
    with pytest.raises(ImproperlyConfigured, match="no manifest.json"):
        build_runtime(make_config(tmp_path))


@pytest.mark.parametrize("content", ["not json", "[]", "{}", '{"profile": null}'])
def test_an_unreadable_manifest_stops_start_up(tmp_path, content):
    write_dataset(tmp_path, [])
    (tmp_path / "manifest.json").write_text(content, encoding="utf-8")
    if content == '{"profile": null}':
        with pytest.raises(ImproperlyConfigured, match="names the profile None"):
            build_runtime(make_config(tmp_path))
    else:
        with pytest.raises(ImproperlyConfigured, match="not a valid P2 manifest"):
            build_runtime(make_config(tmp_path))


@pytest.mark.parametrize("profile", ["demo", "scale", "Fixture", ""])
def test_a_manifest_profile_that_differs_from_the_configured_one_stops_start_up(tmp_path, profile):
    write_dataset(tmp_path, standard_snapshots(), profile=profile)
    with pytest.raises(ImproperlyConfigured) as error:
        build_runtime(make_config(tmp_path))
    assert f"names the profile {profile!r}" in str(error.value)
    assert "'fixture'" in str(error.value)


def test_an_unknown_chain_stops_start_up_with_no_fallback_to_another_chain(tmp_path):
    root = write_dataset(tmp_path, standard_snapshots())
    with pytest.raises(ImproperlyConfigured, match="chain 'chain-99' is not in chains.csv"):
        make_runtime(root, chain="chain-99")


def test_a_missing_file_stops_start_up(tmp_path):
    root = write_dataset(tmp_path, standard_snapshots())
    (root / "inventory_snapshots.csv").unlink()
    with pytest.raises(ImproperlyConfigured, match="missing file: inventory_snapshots.csv"):
        make_runtime(root)


def test_a_missing_column_stops_start_up(tmp_path):
    root = write_dataset(tmp_path, standard_snapshots())
    columns = [c for c in SNAPSHOT_COLUMNS if c != "as_of"]
    write_csv(root / "inventory_snapshots.csv", columns, [])
    with pytest.raises(ImproperlyConfigured, match="lacks the columns: as_of"):
        make_runtime(root)


def test_a_missing_defective_folder_stops_start_up_with_no_fallback_to_clean(tmp_path):
    write_dataset(tmp_path, standard_snapshots())  # no defective/ folder
    with pytest.raises(ImproperlyConfigured, match="defective dataset cannot be used"):
        make_runtime(tmp_path, dataset="defective")


@pytest.mark.parametrize(
    "row, message",
    [
        (snapshot("b-nope", "p1", iso(HOUR)), "unknown branch 'b-nope'"),
        (snapshot("b1", "p-nope", iso(HOUR)), "unknown product 'p-nope'"),
        (snapshot("b1", "p1", iso(HOUR), quantity="many"), "quantity that is not a number"),
    ],
)
def test_a_snapshot_the_files_cannot_explain_stops_start_up(tmp_path, row, message):
    root = write_dataset(tmp_path, [row])
    with pytest.raises(ImproperlyConfigured, match=message):
        make_runtime(root)


def test_the_error_of_a_bad_dataset_is_an_operator_message_not_a_traceback(tmp_path):
    with pytest.raises(ImproperlyConfigured) as error:
        build_runtime(make_config(tmp_path / "nowhere"))
    assert error.value.__cause__ is None  # raised "from None": no confusing chained error


# ---- AppConfig.ready() --------------------------------------------------------------------


def test_ready_loads_the_runtime_when_the_api_is_enabled(tmp_path, settings, monkeypatch):
    monkeypatch.setattr(runtime_module, "_runtime", None)
    settings.INVENTORY = make_config(write_dataset(tmp_path, standard_snapshots()))
    apps.get_app_config("inventory").ready()
    assert get_runtime().config.chain_id == "c1"
    assert [b.branch_id for b in get_runtime().dataset.branches] == ["b1", "b2", "b4"]


def test_ready_fails_clearly_when_the_enabled_data_is_invalid(tmp_path, settings, monkeypatch):
    monkeypatch.setattr(runtime_module, "_runtime", None)
    root = write_dataset(tmp_path, standard_snapshots(), profile="demo")
    settings.INVENTORY = make_config(root)
    with pytest.raises(ImproperlyConfigured, match="names the profile 'demo'"):
        apps.get_app_config("inventory").ready()
    assert runtime_module._runtime is None  # nothing half-loaded


def test_ready_does_nothing_when_the_api_is_disabled(settings, monkeypatch):
    monkeypatch.setattr(runtime_module, "_runtime", None)
    settings.INVENTORY = None
    apps.get_app_config("inventory").ready()
    assert runtime_module._runtime is None
    with pytest.raises(ImproperlyConfigured, match="not enabled"):
        get_runtime()


def test_set_runtime_replaces_the_loaded_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime_module, "_runtime", None)
    runtime = make_runtime(write_dataset(tmp_path, standard_snapshots()))
    set_runtime(runtime)
    assert get_runtime() is runtime
    assert json.loads((tmp_path / "manifest.json").read_text())["profile"] == "fixture"
