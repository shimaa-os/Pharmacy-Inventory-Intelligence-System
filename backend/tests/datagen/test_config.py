from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from apps.datagen.generator.config import (
    PROFILES,
    ConfigError,
    business_day_end_utc,
    canonical_config,
    config_digest,
    demo_profile,
    fixture_profile,
    scale_profile,
)


def test_profiles_are_valid_and_match_the_approved_sizes():
    fixture = fixture_profile()
    assert (fixture.chains, fixture.branches_min, fixture.branches_max) == (2, 3, 3)
    assert fixture.products_per_chain == 40
    assert (fixture.period_start, fixture.period_end) == (date(2026, 4, 1), date(2026, 4, 30))

    demo = demo_profile()
    assert (demo.chains, demo.branches_min, demo.branches_max) == (3, 10, 30)
    assert demo.products_per_chain == 2000
    assert (demo.period_start, demo.period_end) == (date(2026, 5, 1), date(2026, 10, 31))
    assert set(PROFILES) == {"fixture", "demo"}  # the scale profile is never built by default


def test_scale_profile_needs_explicit_sizes():
    with pytest.raises(TypeError):
        scale_profile(seed=1)  # type: ignore[call-arg]
    config = scale_profile(
        seed=1,
        chains=5,
        branches_min=50,
        branches_max=100,
        products_per_chain=10000,
        ingredients=400,
        suppliers_per_chain=20,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 6, 30),
    )
    assert config.profile == "scale"


def test_reference_time_defaults_to_after_the_end_of_the_last_business_day():
    for config in (fixture_profile(), demo_profile()):
        assert config.reference_time.tzinfo is not None
        assert config.reference_time.utcoffset() == timedelta(0)
        assert config.reference_time >= business_day_end_utc(config.period_end) + timedelta(days=3)


def test_the_period_is_inclusive_so_one_day_is_valid():
    config = replace(fixture_profile(), period_start=date(2026, 4, 5), period_end=date(2026, 4, 5))
    assert config.period_start == config.period_end


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"period_start": date(2026, 5, 1)}, "period_start"),
        ({"reference_time": datetime(2026, 4, 30, 12, 0)}, "timezone-aware"),
        ({"reference_time": datetime(2026, 4, 30, 12, 0, tzinfo=UTC)}, "reference_time must not"),
        ({"chains": 0}, "chains"),
        ({"products_per_chain": 0}, "products_per_chain"),
        ({"suppliers_per_chain": 0}, "suppliers_per_chain"),
        ({"group_size_max": 0}, "group_size_max"),
        ({"branches_min": 0}, "branches_min"),
        ({"branches_min": 5, "branches_max": 4}, "branches_min"),
        ({"ingredients": 2}, "ingredients"),
        ({"compound_permille": 1001}, "compound_permille"),
        ({"alt_unit_spelling_permille": -1}, "alt_unit_spelling_permille"),
        ({"tier_product_permille": (200, 500, 200)}, "add up to 1000"),
        ({"tier_product_permille": (1100, -100, 0)}, "non-negative"),
        ({"tier_branch_permille": (1000, 0, 200)}, "tier_branch_permille"),
        ({"tier_branch_permille": (1000, 600, 1001)}, "tier_branch_permille"),
        ({"timezone": "Nowhere/Land"}, "time zone"),
        ({"ingredients": 171_500}, "name space"),
        ({"products_per_chain": 171_500}, "name space"),
        ({"profile": ""}, "profile"),
    ],
)
def test_invalid_configurations_are_rejected(changes, message):
    with pytest.raises(ConfigError, match=message):
        replace(fixture_profile(), **changes)


def test_digest_is_stable_and_depends_on_every_input():
    base = fixture_profile()
    assert config_digest(base) == config_digest(fixture_profile())
    assert len(config_digest(base)) == 64
    for changes in (
        {"seed": base.seed + 1},
        {"products_per_chain": 41},
        {"tier_branch_permille": (1000, 500, 200)},
        {"alt_unit_spelling_permille": 0},
    ):
        assert config_digest(replace(base, **changes)) != config_digest(base)
    assert config_digest(fixture_profile()) != config_digest(demo_profile())


def test_canonical_config_spells_dates_and_times_the_same_way_everywhere():
    canonical = canonical_config(fixture_profile())
    assert canonical["period_start"] == "2026-04-01"
    assert canonical["reference_time"] == "2026-05-05T21:00:00Z"
    assert canonical["tier_product_permille"] == [200, 500, 300]
