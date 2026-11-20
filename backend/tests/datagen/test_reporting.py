"""Reporting days, late reports, withheld rows and silent branches (plan section 4.5)."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from apps.datagen.generator.config import (
    ConfigError,
    business_day_end_utc,
    config_digest,
    default_reference_time,
    fixture_profile,
)
from apps.datagen.generator.reporting import Calendar, report_schedule
from apps.datagen.generator.writers import generate
from tests.datagen.helpers import Dataset, parse


@pytest.fixture(scope="module")
def config():
    return fixture_profile()


def test_late_reports_keep_their_business_date_and_arrive_one_to_three_days_after_the_day(config):
    end = date(2026, 12, 31)
    big = replace(
        config,
        period_start=date(2026, 1, 1),
        period_end=end,
        reference_time=default_reference_time(end),
    )
    calendar = Calendar.build(big)
    reports = [
        report
        for n in range(12)
        for report in report_schedule(big, calendar, f"branch-{n}").values()
    ]
    assert len(reports) == 12 * 365
    late = [r for r in reports if r.late]
    assert 0.015 < len(late) / len(reports) < 0.05  # configured: 3%
    for report in reports:
        delay = report.received_at - business_day_end_utc(report.business_date)
        if report.late:
            assert timedelta(days=1) <= delay <= timedelta(days=3)
        else:
            assert timedelta(minutes=30) <= delay <= timedelta(minutes=360)


def test_report_schedule_is_deterministic_and_independent_per_branch(config):
    calendar = Calendar.build(config)
    first = report_schedule(config, calendar, "branch-01-01")
    assert report_schedule(config, calendar, "branch-01-01") == first
    assert report_schedule(config, calendar, "branch-01-02") != first


def test_a_late_day_counts_as_reported_with_its_sales_and_returns(config, tmp_path):
    always_late = replace(config, late_report_permille=1000)
    generate(always_late, tmp_path)
    data = Dataset(tmp_path)
    assert len(data.reporting) == 6 * 30  # every day is reported once received
    for row in data.reporting:
        delay = parse(row["first_received_at"]) - business_day_end_utc(
            date.fromisoformat(row["business_date"])
        )
        assert timedelta(days=1) <= delay <= timedelta(days=3)
    for row in data.ledger:
        if row["type"] in ("sale", "return"):
            assert parse(row["recorded_at"]) - business_day_end_utc(
                date.fromisoformat(row["business_date"])
            ) >= timedelta(days=1)
    assert data.withheld == []  # the default reference time leaves room for 3 days of delay


def test_rows_recorded_after_the_reference_time_are_withheld_to_the_ground_truth(config, tmp_path):
    end = business_day_end_utc(config.period_end)
    early = replace(config, reference_time=end + timedelta(hours=1))
    generate(early, tmp_path)
    data = Dataset(tmp_path)
    reference = early.reference_time
    assert all(parse(r["recorded_at"]) <= reference for r in data.ledger)
    assert all(parse(r["last_received_at"]) <= reference for r in data.reporting)
    assert data.withheld, "nothing was withheld although the reference time is early"
    assert {r["reason"] for r in data.withheld} == {"not_yet_received"}
    assert {r["kind"] for r in data.withheld} == {"transaction", "reporting_day"}
    assert all(parse(r["recorded_at"]) > reference for r in data.withheld)
    # A report that arrives after the reference time leaves its day "not reported" at that time.
    withheld_days = {
        (r["branch_id"], r["business_date"]) for r in data.withheld if r["kind"] == "reporting_day"
    }
    reported = {(r["branch_id"], r["business_date"]) for r in data.reporting}
    assert withheld_days and not withheld_days & reported
    # Nothing is lost: observed plus withheld equal the clean run.
    clean = tmp_path / "clean"
    generate(config, clean)
    clean_data = Dataset(clean)
    assert len(data.ledger) + sum(r["kind"] == "transaction" for r in data.withheld) == len(
        clean_data.ledger
    )
    assert len(data.reporting) + len(withheld_days) == len(clean_data.reporting)


def test_a_silent_branch_has_no_rows_of_any_type_after_its_last_reported_date(config, tmp_path):
    stop = date(2026, 4, 14)
    silent = replace(config, silent_branches=(("branch-01-02", stop),))
    generate(silent, tmp_path)
    data = Dataset(tmp_path)
    assert all(
        date.fromisoformat(r["business_date"]) <= stop
        for r in data.ledger
        if r["branch_id"] == "branch-01-02"
    )
    assert (
        max(r["business_date"] for r in data.reporting if r["branch_id"] == "branch-01-02")
        == stop.isoformat()
    )
    assert {r["type"] for r in data.ledger if r["branch_id"] == "branch-01-02"} >= {"sale"}
    for snap in (s for s in data.snapshots if s["branch_id"] == "branch-01-02"):
        assert parse(snap["as_of"]) == business_day_end_utc(
            stop
        )  # keeps the as_of of its last report
    assert {s["as_of"] for s in data.snapshots if s["branch_id"] == "branch-01-01"} != {
        s["as_of"] for s in data.snapshots if s["branch_id"] == "branch-01-02"
    }
    # What really happened goes to the ground truth, with the reason.
    withheld = [r for r in data.withheld if r["branch_id"] == "branch-01-02"]
    assert withheld and {r["reason"] for r in withheld} == {"branch_silent"}
    assert {r["kind"] for r in withheld} == {"transaction", "reporting_day"}
    assert sum(r["kind"] == "reporting_day" for r in withheld) == 16  # 15 to 30 April
    assert all(date.fromisoformat(r["business_date"]) > stop for r in withheld)
    # Other branches are untouched.
    clean = tmp_path / "clean"
    generate(config, clean)
    other = lambda d: [r for r in d.ledger if r["branch_id"] != "branch-01-02"]  # noqa: E731
    assert other(data) == other(Dataset(clean))


def test_the_snapshot_of_a_silent_branch_reconciles_with_its_observed_ledger(config, tmp_path):
    silent = replace(config, silent_branches=(("branch-02-01", date(2026, 4, 10)),))
    generate(silent, tmp_path)
    data = Dataset(tmp_path)
    totals: dict[str, int] = {}
    for row in data.ledger:
        if row["branch_id"] == "branch-02-01":
            key = row["product_id"]
            totals[key] = totals.get(key, 0) + int(row["quantity_delta"])
    for snap in (s for s in data.snapshots if s["branch_id"] == "branch-02-01"):
        assert int(snap["quantity"]) == totals.get(snap["product_id"], 0)


def test_the_lost_demand_of_a_silent_branch_is_kept_in_the_truth(config, tmp_path):
    silent = replace(config, silent_branches=(("branch-01-01", date(2026, 4, 5)),))
    generate(silent, tmp_path)
    clean = tmp_path / "clean"
    generate(config, clean)
    assert Dataset(tmp_path).lost == Dataset(clean).lost


def test_silent_branches_are_validated(config, tmp_path):
    with pytest.raises(ConfigError, match="inside the period"):
        replace(config, silent_branches=(("branch-01-01", config.period_end),))
    with pytest.raises(ConfigError, match="inside the period"):
        replace(config, silent_branches=(("branch-01-01", date(2026, 3, 31)),))
    with pytest.raises(ConfigError, match="twice"):
        replace(
            config,
            silent_branches=(
                ("branch-01-01", date(2026, 4, 5)),
                ("branch-01-01", date(2026, 4, 6)),
            ),
        )
    unknown = replace(config, silent_branches=(("branch-09-09", date(2026, 4, 5)),))
    with pytest.raises(ConfigError, match="do not exist"):
        generate(unknown, tmp_path)


def test_the_silent_branch_list_is_part_of_the_configuration_digest(config):
    other = replace(config, silent_branches=(("branch-01-01", date(2026, 4, 5)),))
    assert config_digest(other) != config_digest(config)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"sale_probability_permille": (300, 170)}, "sale_probability_permille"),
        ({"sale_probability_permille": (0, 170, 50)}, "sale_probability_permille"),
        ({"sale_units_mean_x10": (40, 25, 0)}, "sale_units_mean_x10"),
        ({"sale_units_mean_x10": (40, 25, 9)}, "sale_units_mean_x10"),
        ({"sale_units_mean_x10": (301, 25, 15)}, "sale_units_mean_x10"),
        ({"max_units_per_sale_day": 0}, "max_units_per_sale_day"),
        ({"return_probability_permille": 1001}, "return_probability_permille"),
        ({"restockable_permille": -1}, "restockable_permille"),
        ({"return_max_lag_days": -1}, "return_max_lag_days"),
        ({"review_interval_days": (28, 14)}, "review_interval_days"),
        ({"order_cover_days": (0, 5)}, "order_cover_days"),
        ({"lead_time_days": (3, 2)}, "lead_time_days"),
        ({"late_delay_days": (1, 0)}, "late_delay_days"),
        ({"late_report_permille": 1001}, "late_report_permille"),
        ({"normal_report_minutes": (30, 24 * 60)}, "normal_report_minutes"),
        ({"own_record_minutes": (30, 24 * 60)}, "own_record_minutes"),
        ({"own_record_minutes": (0, 60)}, "own_record_minutes"),
        ({"own_record_minutes": (90, 60)}, "own_record_minutes"),
        ({"duplicate_permille": 1001}, "duplicate_permille"),
        ({"spike_permille": -1}, "spike_permille"),
        ({"silent_branches_per_chain": -1}, "silent_branches_per_chain"),
        ({"very_old_days": 0}, "very_old_days"),
        ({"timezone": ""}, "time zone"),  # not a ConfigError of its own before
        ({"timezone": "../etc"}, "time zone"),
        ({"very_old_days": 4}, "very_old_days"),  # shorter than the 5-day margin
        ({"silent_gap_days": 3}, "silent_gap_days"),  # not above the longest late delay
        ({"spike_factor": 1}, "spike_factor"),
        ({"spike_min_units": 30}, "spike_min_units"),  # not above the simulator cap
        ({"max_units_per_sale_day": 40}, "spike_min_units"),  # the cap moved above it
        ({"zero_gap_window_days": 1}, "zero_gap_window_days"),
    ],
)
def test_invalid_simulation_parameters_are_rejected(config, changes, message):
    with pytest.raises(ConfigError, match=message):
        replace(config, **changes)


def test_reference_time_is_utc_aware(config):
    assert config.reference_time.tzinfo is not None
    assert config.reference_time == datetime(2026, 5, 5, 21, 0, tzinfo=UTC)


def test_a_mean_of_exactly_one_unit_is_accepted_and_sells_one_unit_a_day(config, tmp_path):
    """The lower bound of ``sale_units_mean_x10`` is 10: a mean of one unit, every sale one unit."""
    one = replace(config, sale_units_mean_x10=(10, 10, 10))
    generate(one, tmp_path)
    sales = [int(r["quantity_delta"]) for r in Dataset(tmp_path).ledger if r["type"] == "sale"]
    assert sales and set(sales) == {-1}


def test_own_record_minutes_move_only_receipts_and_adjustments(config, tmp_path):
    late = replace(config, own_record_minutes=(600, 700))
    generate(config, tmp_path / "base")
    generate(late, tmp_path / "late")
    base, moved = Dataset(tmp_path / "base"), Dataset(tmp_path / "late")
    assert moved.reporting == base.reporting  # the report times use normal_report_minutes
    for row in moved.ledger:
        day_end = business_day_end_utc(date.fromisoformat(row["business_date"]))
        if row["type"] in ("receipt", "adjustment"):
            assert (
                timedelta(minutes=600)
                <= parse(row["recorded_at"]) - day_end
                <= timedelta(minutes=700)
            )
    sale_rows = lambda d: [r for r in d.ledger if r["type"] in ("sale", "return")]  # noqa: E731
    assert sale_rows(moved) == sale_rows(base)


def test_no_report_received_before_the_reference_time_is_a_clear_config_error(config, tmp_path):
    """A one-day period whose reference time is the end of that day: no report has arrived yet."""
    day = date(2026, 4, 5)
    too_early = replace(
        config, period_start=day, period_end=day, reference_time=business_day_end_utc(day)
    )
    with pytest.raises(ConfigError, match="no sales report of branch branch-01-01 was received"):
        generate(too_early, tmp_path)


def test_very_old_days_equal_to_the_reference_margin_is_accepted_and_clean_data_has_no_issue(
    config, tmp_path
):
    from apps.datagen.generator.quality import detect

    edge = replace(config, very_old_days=5)  # the margin between period_end and reference_time
    generate(edge, tmp_path)
    assert detect(edge, tmp_path, tmp_path) == []
