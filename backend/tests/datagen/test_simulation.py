"""Clean-data invariants of the daily simulation (ADR-0011, plan section 7, batch B).

The tests read the files the generator writes, so they check the output and not the internals.
"""

from collections import Counter
from dataclasses import replace
from datetime import date, timedelta

import pytest

from apps.datagen.generator.config import (
    TIERS,
    business_day_end_utc,
    default_reference_time,
    fixture_profile,
)
from apps.datagen.generator.writers import generate
from tests.datagen.helpers import CAIRO, ORDER, Dataset, parse, read


@pytest.fixture(scope="module")
def config():
    return fixture_profile()


@pytest.fixture(scope="module")
def data(config, tmp_path_factory):
    root = tmp_path_factory.mktemp("clean")
    generate(config, root)
    return Dataset(root)


def test_every_transaction_belongs_to_an_assortment_pair(data):
    assert {(r["branch_id"], r["product_id"]) for r in data.ledger} <= set(data.tier)
    assert {(s["branch_id"], s["product_id"]) for s in data.snapshots} == set(data.tier)


def test_one_opening_adjustment_per_pair_at_period_start(data, config):
    openings = [r for r in data.ledger if r["type"] == "adjustment"]
    assert len(openings) == len(data.tier) == 152
    assert {r["business_date"] for r in openings} == {config.period_start.isoformat()}
    assert len({(r["branch_id"], r["product_id"]) for r in openings}) == 152
    assert all(int(r["quantity_delta"]) > 0 for r in openings)


def test_stock_equation_holds_for_every_pair(data):
    """EndingStock = Opening + Receipts + RestockedUnits - SoldUnits, and it equals the snapshot."""
    snapshot = {(s["branch_id"], s["product_id"]): int(s["quantity"]) for s in data.snapshots}
    for pair, rows in data.by_pair().items():
        opening = sum(int(r["quantity_delta"]) for r in rows if r["type"] == "adjustment")
        receipts = sum(int(r["quantity_delta"]) for r in rows if r["type"] == "receipt")
        restocked = sum(int(r["restocked_units"]) for r in rows if r["type"] == "return")
        sold = sum(-int(r["quantity_delta"]) for r in rows if r["type"] == "sale")
        assert snapshot[pair] == opening + receipts + restocked - sold, pair


def test_stock_is_never_negative_and_sales_never_exceed_available_stock(data):
    for pair, rows in data.by_pair().items():
        stock = 0
        ordered = sorted(rows, key=lambda r: (r["business_date"], ORDER[r["type"]]))
        for row in ordered:
            delta = int(row["quantity_delta"])
            if row["type"] == "sale":
                assert -delta <= stock, (pair, row["business_date"])
            stock += delta
            assert stock >= 0, (pair, row["business_date"])


def test_returns_are_bounded_by_sales_and_restocked_units_by_returned_units(data):
    for pair, rows in data.by_pair().items():
        sold = returned = 0
        for row in sorted(rows, key=lambda r: (r["business_date"], ORDER[r["type"]])):
            if row["type"] == "sale":
                sold += -int(row["quantity_delta"])
            elif row["type"] == "return":
                r, x = int(row["returned_units"]), int(row["restocked_units"])
                assert 0 <= x <= r
                assert int(row["quantity_delta"]) == x  # only restocked units change the stock
                returned += r
            assert returned <= sold, pair
    assert any(r["type"] == "return" for r in data.ledger)


def test_return_fields_belong_to_return_rows_only(data):
    for row in data.ledger:
        if row["type"] == "return":
            assert row["returned_units"] != "" and row["restocked_units"] != ""
        else:
            assert row["returned_units"] == "" and row["restocked_units"] == ""


def test_the_fixture_contains_a_stockout_and_a_low_cover_case(data):
    assert data.lost, "no lost demand: no stockout in the fixture"
    pairs_with_lost = {(r["branch_id"], r["product_id"]) for r in data.lost}
    assert pairs_with_lost  # observed sales were capped by stock for these pairs
    assert all(int(r["lost_units"]) > 0 for r in data.lost)
    low = [s for s in data.snapshots if 0 < int(s["quantity"]) <= 3]
    assert low, "no pair ends with low (but not zero) stock"


def test_lost_demand_is_only_in_the_ground_truth_never_in_the_ledger(data):
    assert {r["type"] for r in data.ledger} == {"adjustment", "receipt", "sale", "return"}
    assert set(data.lost[0]) == {
        "chain_id",
        "branch_id",
        "product_id",
        "business_date",
        "lost_units",
    }


def test_business_date_is_the_cairo_date_of_the_noon_anchor_and_recorded_after_the_day(data):
    for row in data.ledger:
        occurred = parse(row["occurred_at"])
        day = date.fromisoformat(row["business_date"])
        assert occurred.astimezone(CAIRO).date() == day
        assert occurred.astimezone(CAIRO).hour == 12
        assert parse(row["recorded_at"]) > business_day_end_utc(day)


@pytest.mark.parametrize(
    ("start", "end", "dst_day"),
    [
        (date(2026, 4, 22), date(2026, 4, 26), date(2026, 4, 24)),
        (date(2026, 10, 27), date(2026, 10, 31), date(2026, 10, 29)),
    ],
)
def test_business_date_is_correct_on_the_dst_days(config, tmp_path, start, end, dst_day):
    small = replace(
        config,
        chains=1,
        period_start=start,
        period_end=end,
        reference_time=default_reference_time(end),
    )
    generate(small, tmp_path)
    ledger = Dataset(tmp_path).ledger
    assert any(r["business_date"] == dst_day.isoformat() for r in Dataset(tmp_path).reporting)
    for row in ledger:
        occurred = parse(row["occurred_at"])
        assert occurred.astimezone(CAIRO).date() == date.fromisoformat(row["business_date"])
        assert parse(row["recorded_at"]) > business_day_end_utc(
            date.fromisoformat(row["business_date"])
        )
    # DST starts at 00:00 on 2026-04-24 and ends at 24:00 on 2026-10-29: noon is UTC+3 on both days.
    expected = {date(2026, 4, 24): "09:00:00", date(2026, 10, 29): "09:00:00"}[dst_day]
    stamps = {r["occurred_at"] for r in ledger if r["business_date"] == dst_day.isoformat()}
    assert stamps and all(s.endswith(expected + "Z") for s in stamps)


def test_every_day_of_a_branch_has_one_report_and_a_zero_sales_day_is_still_reported(data, config):
    days = (config.period_end - config.period_start).days + 1
    per_branch = Counter(r["branch_id"] for r in data.reporting)
    assert set(per_branch.values()) == {days} and len(per_branch) == 6
    assert len({(r["branch_id"], r["business_date"]) for r in data.reporting}) == len(
        data.reporting
    )
    sale_days = {
        (r["branch_id"], r["business_date"]) for r in data.ledger if r["type"] in ("sale", "return")
    }
    reported = {(r["branch_id"], r["business_date"]) for r in data.reporting}
    assert sale_days <= reported  # no sale or return without a reporting record
    # A reported zero-sales day exists for a pair: the day is reported, the pair has no sale.
    pair_sale_days = {
        (r["branch_id"], r["product_id"], r["business_date"])
        for r in data.ledger
        if r["type"] == "sale"
    }
    pair_days = {(b, p, d) for (b, p) in data.tier for (b2, d) in reported if b2 == b}
    assert pair_days - pair_sale_days, "no reported day without a sale for a pair"


def test_a_reported_day_without_any_transaction_is_distinguishable_from_a_missing_day(
    config, tmp_path
):
    quiet = replace(config, sale_probability_permille=(1, 1, 1))
    generate(quiet, tmp_path)
    data = Dataset(tmp_path)
    reported = {(r["branch_id"], r["business_date"]) for r in data.reporting}
    with_rows = {
        (r["branch_id"], r["business_date"]) for r in data.ledger if r["type"] != "adjustment"
    }
    assert len(reported) == 6 * 30
    assert reported - with_rows, "a whole branch-day with no transaction must still be reported"


def test_reporting_rows_follow_adr_0009(data):
    for row in data.reporting:
        assert row["first_received_at"] == row["last_received_at"]
        assert row["submission_count"] == "1" and row["source"] == "synthetic"
        assert parse(row["first_received_at"]) > business_day_end_utc(
            date.fromisoformat(row["business_date"])
        )


def test_sale_and_return_rows_are_recorded_when_the_days_report_is_received(data):
    received = {
        (r["branch_id"], r["business_date"]): r["first_received_at"] for r in data.reporting
    }
    for row in data.ledger:
        if row["type"] in ("sale", "return"):
            assert row["recorded_at"] == received[(row["branch_id"], row["business_date"])]


def test_receipt_and_adjustment_rows_have_their_own_time_after_the_day(data):
    own = [r for r in data.ledger if r["type"] in ("receipt", "adjustment")]
    assert own
    received = {
        (r["branch_id"], r["business_date"]): r["first_received_at"] for r in data.reporting
    }
    assert any(r["recorded_at"] != received[(r["branch_id"], r["business_date"])] for r in own)
    for row in own:
        day = date.fromisoformat(row["business_date"])
        delay = parse(row["recorded_at"]) - business_day_end_utc(day)
        assert timedelta(0) < delay < timedelta(days=1)


def test_clean_fixture_withholds_nothing(data):
    assert data.withheld == []


def test_snapshot_as_of_is_the_end_of_the_last_reported_day(data, config):
    expected = business_day_end_utc(config.period_end)
    for snap in data.snapshots:
        assert parse(snap["as_of"]) == expected
        assert parse(snap["received_at"]) > expected and snap["source"] == "synthetic"


def test_ledger_rows_are_ordered_and_external_refs_are_unique(data):
    refs = [r["external_ref"] for r in data.ledger]
    assert len(set(refs)) == len(refs)
    for f in sorted((data.root / "transactions").rglob("*.csv")):
        rows = read(f)
        keys = [(r["business_date"], r["product_id"], ORDER[r["type"]]) for r in rows]
        assert keys == sorted(keys), f.name


def test_the_ledger_is_split_per_branch(data):
    files = sorted((data.root / "transactions").rglob("*.csv"))
    assert [f.relative_to(data.root / "transactions").as_posix() for f in files] == [
        "chain-01/branch-01-01.csv",
        "chain-01/branch-01-02.csv",
        "chain-01/branch-01-03.csv",
        "chain-02/branch-02-01.csv",
        "chain-02/branch-02-02.csv",
        "chain-02/branch-02-03.csv",
    ]
    for f in files:
        assert {r["branch_id"] for r in read(f)} == {f.stem}


def test_output_does_not_depend_on_the_chunk_size(config, tmp_path):
    a = generate(config, tmp_path / "one", chunk_size=1)
    b = generate(config, tmp_path / "many", chunk_size=100_000)
    assert a == b


def test_tiers_sell_at_different_rates(data):
    demand_days: dict[str, int] = Counter()
    pairs = Counter(data.tier.values())
    sold_days = {
        (r["branch_id"], r["product_id"], r["business_date"])
        for r in data.ledger
        if r["type"] == "sale"
    }
    lost_days = {(r["branch_id"], r["product_id"], r["business_date"]) for r in data.lost}
    for key in sold_days | lost_days:
        demand_days[data.tier[key[:2]]] += 1
    rate = {t: demand_days[t] / (pairs[t] * 30) for t in TIERS}
    assert rate["core"] > rate["regular"] > rate["tail"]


def untraceable_units(rows, lag_days):
    """Returned units of a pair that no sale of the last ``lag_days`` days (the same day counts)
    can account for. Each returned unit is matched with a still unmatched sold unit of that
    window, oldest first."""
    lag = timedelta(days=lag_days)
    left = {
        date.fromisoformat(r["business_date"]): -int(r["quantity_delta"])
        for r in rows
        if r["type"] == "sale"
    }
    returns = sorted(
        (date.fromisoformat(r["business_date"]), int(r["returned_units"]))
        for r in rows
        if r["type"] == "return"
    )
    missing = 0
    for day, units in returns:
        for sale_day in sorted(left):
            if units == 0:
                break
            if day - lag <= sale_day <= day and left[sale_day] > 0:
                taken = min(units, left[sale_day])
                left[sale_day] -= taken
                units -= taken
        missing += units
    return missing


def test_every_returned_unit_traces_to_a_sale_of_the_pair_within_the_lag_limit(data, config):
    """Plan section 5: a return comes from the sales of its pair, at most ``return_max_lag_days``
    days earlier. The generator keeps this for every returned unit of every pair."""
    pairs = data.by_pair()
    assert any(r["type"] == "return" for rows in pairs.values() for r in rows)
    for pair, rows in pairs.items():
        assert untraceable_units(rows, config.return_max_lag_days) == 0, pair


def test_the_traceability_check_detects_a_return_that_is_too_late_or_too_large():
    def row(kind, day, **fields):
        return {"type": kind, "business_date": day, "quantity_delta": "0", **fields}

    sale = row("sale", "2026-04-01", quantity_delta="-3")
    assert untraceable_units([sale, row("return", "2026-04-15", returned_units="3")], 14) == 0
    assert untraceable_units([sale, row("return", "2026-04-16", returned_units="3")], 14) == 3
    assert untraceable_units([sale, row("return", "2026-04-02", returned_units="5")], 14) == 2
