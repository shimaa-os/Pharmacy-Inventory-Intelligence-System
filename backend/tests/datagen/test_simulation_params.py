"""The simulation defaults (plan section 5) behave as configured, pair by pair."""

from dataclasses import replace
from datetime import date

import pytest

from apps.datagen.generator.config import default_reference_time, fixture_profile
from apps.datagen.generator.reporting import Calendar
from apps.datagen.generator.simulation import (
    average_demand_x1000,
    order_up_to_level,
    simulate_pair,
)

YEAR_END = date(2026, 12, 31)


@pytest.fixture(scope="module")
def config():
    return replace(
        fixture_profile(),
        period_start=date(2026, 1, 1),
        period_end=YEAR_END,
        reference_time=default_reference_time(YEAR_END),
    )


@pytest.fixture(scope="module")
def calendar(config):
    return Calendar.build(config)


def run(config, calendar, tier_number, n=120, lead=5):
    return [
        simulate_pair(config, calendar, "branch-01-01", f"prod-01-{i:04d}", tier_number, lead)
        for i in range(1, n + 1)
    ]


@pytest.mark.parametrize(("tier_number", "probability"), [(0, 0.30), (1, 0.17), (2, 0.05)])
def test_demand_days_follow_the_sale_probability_of_the_tier(
    config, calendar, tier_number, probability
):
    pairs = run(config, calendar, tier_number)
    share = sum(p.demand_days for p in pairs) / (len(pairs) * len(calendar.days))
    assert probability - 0.02 < share < probability + 0.02


@pytest.mark.parametrize(("tier_number", "mean"), [(0, 4.0), (1, 2.5), (2, 1.5)])
def test_units_on_a_demand_day_follow_the_configured_mean(config, calendar, tier_number, mean):
    pairs = run(config, calendar, tier_number)
    demand = sum(-e.quantity_delta for p in pairs for e in p.events if e.type == "sale") + sum(
        lost.lost_units for p in pairs for lost in p.lost_demand
    )
    days = sum(p.demand_days for p in pairs)
    assert mean - 0.25 < demand / days < mean + 0.25


def test_returns_are_about_two_percent_of_sale_days_and_seventy_percent_restockable(
    config, calendar
):
    pairs = run(config, calendar, 0)
    sale_days = sum(1 for p in pairs for e in p.events if e.type == "sale")
    returns = [e for p in pairs for e in p.events if e.type == "return"]
    assert 0.010 < len(returns) / sale_days < 0.035
    returned = sum(e.returned_units for e in returns)
    restocked = sum(e.restocked_units for e in returns)
    assert 0.62 < restocked / returned < 0.78


def test_replenishment_is_imperfect_so_stockouts_happen_in_the_fixture_window():
    fixture = fixture_profile()
    window = Calendar.build(fixture)  # the 30 days of the fixture
    pairs = [
        simulate_pair(fixture, window, "branch-01-01", f"prod-01-{i:04d}", 0, 5)
        for i in range(1, 121)
    ]
    with_lost = sum(1 for p in pairs if p.lost_demand)
    assert len(pairs) // 4 < with_lost < len(pairs)  # many pairs run out of stock, not all


def test_a_pair_does_not_depend_on_other_pairs_or_on_the_order_of_calls(config, calendar):
    forward = run(config, calendar, 1, n=10)
    backward = [
        simulate_pair(config, calendar, "branch-01-01", f"prod-01-{i:04d}", 1, 5)
        for i in range(10, 0, -1)
    ][::-1]  # the pairs are simulated in reverse order, then put back in product order
    one = simulate_pair(config, calendar, "branch-01-01", "prod-01-0007", 1, 5)
    assert forward == backward
    assert forward[6] == one


def test_the_lead_time_changes_arrivals_and_a_missing_one_falls_back_to_the_range(config, calendar):
    short = simulate_pair(config, calendar, "branch-01-01", "prod-01-0003", 0, 2)
    default = simulate_pair(config, calendar, "branch-01-01", "prod-01-0003", 0, None)
    assert short != default
    assert default == simulate_pair(config, calendar, "branch-01-01", "prod-01-0003", 0, None)


def test_average_demand_is_probability_times_mean(config):
    assert [average_demand_x1000(config, t) for t in range(3)] == [1200, 425, 75]


def test_order_up_to_level_adds_the_cover_on_top_of_the_interval_and_the_lead_time():
    # (14 + 5 + 10) days x 1.2 units a day = 34.8 -> 35. The cover alone (10 days) would give 12.
    assert order_up_to_level(14, 5, 10, 1200) == 35
    assert order_up_to_level(28, 10, 35, 425) == 31  # 73 x 0.425 = 31.025
    assert order_up_to_level(14, 2, 10, 75) == 2  # 26 x 0.075 = 1.95 -> 2
    assert order_up_to_level(1, 1, 1, 1) == 1  # never below one unit
    assert order_up_to_level(14, 5, 10, 1200) > order_up_to_level(14, 5, 0, 1200)


def test_a_larger_cover_means_less_lost_demand(config, calendar):
    def lost(cover):
        cfg = replace(config, order_cover_days=(cover, cover))
        return sum(
            sum(x.lost_units for x in simulate_pair(cfg, calendar, "b", f"p{i}", 1, 5).lost_demand)
            for i in range(60)
        )

    assert lost(35) < lost(10)
