"""The environment parsing of the inventory API (ADR-0013 G3, H2, H10). Pure: no file is read."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured

from apps.inventory.config import (
    DEMO_EVALUATION_TIME_DEFAULT,
    FIXTURE_REFERENCE_TIME_DEFAULT,
    SUPPORTED_PROFILE,
    InventoryConfig,
    load_inventory_config,
)

ENABLED = {"INVENTORY_DATA_DIR": "/data/fixture", "INVENTORY_CHAIN_ID": "chain-01"}


def load(env=None, *, debug=False):
    return load_inventory_config({**(env or {})}, debug=debug)


# ---- enabled or disabled ------------------------------------------------------------------


def test_without_a_data_dir_the_api_is_disabled():
    assert load({}) is None
    assert load({"INVENTORY_DATA_DIR": ""}) is None
    assert load({"INVENTORY_DATA_DIR": "   "}) is None


def test_a_disabled_api_does_not_need_or_read_the_other_settings():
    env = {"FRESHNESS_MAX_AGE_HOURS": "garbage", "INVENTORY_CHAIN_ID": ""}
    assert load(env) is None


def test_the_normal_mode_defaults_to_a_clean_dataset_and_24_hours():
    config = load(ENABLED)
    assert isinstance(config, InventoryConfig)
    assert config.data_dir == Path("/data/fixture")
    assert (config.chain_id, config.mode, config.dataset) == ("chain-01", "system", "clean")
    assert config.max_age == timedelta(hours=24)
    assert config.reference_time is None and config.demo_evaluation_time is None


def test_the_chain_is_required_when_the_api_is_enabled():
    with pytest.raises(ImproperlyConfigured, match="INVENTORY_CHAIN_ID"):
        load({"INVENTORY_DATA_DIR": "/data/fixture"})
    with pytest.raises(ImproperlyConfigured, match="INVENTORY_CHAIN_ID"):
        load({"INVENTORY_DATA_DIR": "/data/fixture", "INVENTORY_CHAIN_ID": "  "})


@pytest.mark.parametrize("value", ["0", "-1", "abc", "1.5", "+5", "24h", "٣"])
def test_an_invalid_max_age_stops_start_up(value):
    with pytest.raises(ImproperlyConfigured, match="FRESHNESS_MAX_AGE_HOURS"):
        load({**ENABLED, "FRESHNESS_MAX_AGE_HOURS": value})


def test_the_max_age_is_configurable():
    assert load({**ENABLED, "FRESHNESS_MAX_AGE_HOURS": "48"}).max_age == timedelta(hours=48)


# ---- mode and dataset guards --------------------------------------------------------------


def test_an_unknown_mode_or_dataset_stops_start_up_even_when_the_api_is_disabled():
    with pytest.raises(ImproperlyConfigured, match="FRESHNESS_MODE"):
        load({"FRESHNESS_MODE": "fast"})
    with pytest.raises(ImproperlyConfigured, match="INVENTORY_DATASET"):
        load({"INVENTORY_DATASET": "other"})


def test_demo_mode_is_rejected_when_debug_is_false():
    with pytest.raises(ImproperlyConfigured, match="demo is rejected when DEBUG is false"):
        load({**ENABLED, "FRESHNESS_MODE": "demo"}, debug=False)
    with pytest.raises(ImproperlyConfigured, match="demo is rejected when DEBUG is false"):
        load({"FRESHNESS_MODE": "demo"}, debug=False)  # also when the API is disabled


def test_demo_mode_is_allowed_with_debug():
    config = load({**ENABLED, "FRESHNESS_MODE": "demo"}, debug=True)
    assert config.mode == "demo"


@pytest.mark.parametrize("mode_env", [{}, {"FRESHNESS_MODE": "system"}])
@pytest.mark.parametrize("debug", [False, True])
def test_the_defective_dataset_is_allowed_only_in_demo_mode(mode_env, debug):
    with pytest.raises(ImproperlyConfigured, match="defective is allowed only when"):
        load({**ENABLED, **mode_env, "INVENTORY_DATASET": "defective"}, debug=debug)


def test_the_defective_dataset_is_selected_only_explicitly():
    assert load(ENABLED).dataset == "clean"
    config = load(
        {**ENABLED, "FRESHNESS_MODE": "demo", "INVENTORY_DATASET": "defective"}, debug=True
    )
    assert config.dataset == "defective"


# ---- the two fixed times ------------------------------------------------------------------


def test_the_demo_defaults_are_the_two_fixed_constants_of_the_fixture_profile():
    config = load({**ENABLED, "FRESHNESS_MODE": "demo"}, debug=True)
    assert FIXTURE_REFERENCE_TIME_DEFAULT == "2026-05-05T21:00:00Z"
    assert DEMO_EVALUATION_TIME_DEFAULT == "2026-04-30T21:00:00Z"
    assert config.reference_time == datetime(2026, 5, 5, 21, 0, tzinfo=UTC)
    assert config.demo_evaluation_time == datetime(2026, 4, 30, 21, 0, tzinfo=UTC)
    assert SUPPORTED_PROFILE == "fixture"


def test_reference_time_and_evaluation_time_are_two_separate_values():
    config = load({**ENABLED, "FRESHNESS_MODE": "demo"}, debug=True)
    assert config.reference_time != config.demo_evaluation_time
    assert config.reference_time - config.demo_evaluation_time == timedelta(days=5)


@pytest.mark.parametrize(
    "name", ["FRESHNESS_DEMO_EVALUATION_TIME", "INVENTORY_FIXTURE_REFERENCE_TIME"]
)
@pytest.mark.parametrize(
    "bad, message",
    [
        ("2026-04-30T21:00:00", "timezone"),  # naive
        ("2026-04-30", "timezone"),  # a date has no timezone
        ("yesterday", "ISO 8601"),
        ("30/04/2026 21:00", "ISO 8601"),
    ],
)
def test_an_invalid_or_naive_demo_time_stops_start_up_in_demo_mode(name, bad, message):
    env = {**ENABLED, "FRESHNESS_MODE": "demo", name: bad}
    with pytest.raises(ImproperlyConfigured, match=f"{name}.*{message}"):
        load(env, debug=True)


def test_an_offset_timestamp_is_normalised_to_utc():
    env = {
        **ENABLED,
        "FRESHNESS_MODE": "demo",
        "FRESHNESS_DEMO_EVALUATION_TIME": "2026-05-01T00:00:00+03:00",
    }
    assert load(env, debug=True).demo_evaluation_time == datetime(2026, 4, 30, 21, 0, tzinfo=UTC)


def test_demo_settings_have_no_effect_in_normal_mode_not_even_validation():
    env = {
        **ENABLED,
        "FRESHNESS_DEMO_EVALUATION_TIME": "garbage",
        "INVENTORY_FIXTURE_REFERENCE_TIME": "also garbage",
    }
    config = load(env)  # normal mode: they are not read
    assert config.mode == "system"
    assert config.demo_evaluation_time is None and config.reference_time is None
    same_without = load(ENABLED)
    assert config == same_without
