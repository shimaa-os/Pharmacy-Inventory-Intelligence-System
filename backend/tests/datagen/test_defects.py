"""The defect injector and the detectors (plan section 6, batch C).

The tests read the files the generator writes. The clean dataset is at the root of the output, the
defective copy under ``defective/`` and the truth in ``ground_truth/``.
"""

import json
from collections import Counter
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from apps.datagen.generator.config import (
    DEFECT_RATE_FIELDS,
    ConfigError,
    default_reference_time,
    fixture_profile,
)
from apps.datagen.generator.defects import (
    DEFECT_TYPES,
    DEFECTIVE_DIR,
    DUPLICATE_TRANSACTION,
    FUTURE_DATE,
    INJECTED_FILE,
    MISSING_AS_OF,
    MISSING_LEAD_TIME,
    NEGATIVE_QUANTITY,
    SALES_WITHOUT_REPORTING_RECORD,
    SPIKE,
    SPIKE_MIN_PAIR_SALES,
    SPIKE_RATIO,
    UNKNOWN_PRODUCT_CODE,
    VERY_OLD_AS_OF,
    ZERO_SALES_GAP,
    InjectedDefect,
    defect_count,
    expected_issues,
)
from apps.datagen.generator.quality import (
    ISSUE_TYPES,
    ISSUES_FILE,
    REPORT_FILE,
    _strength_issues,
    detect,
)
from apps.datagen.generator.writers import generate, generate_dataset
from tests.datagen.helpers import Dataset, parse, read

SEEDS = (20260401, 1, 2)


def bigger(seed):
    """More branches, products and days than the fixture: 2 chains x 5 branches, 90 days."""
    return replace(
        fixture_profile(seed),
        period_end=date(2026, 6, 29),
        reference_time=default_reference_time(date(2026, 6, 29)),
        branches_min=5,
        branches_max=5,
        products_per_chain=120,
    )


class Observed:
    """The defective dataset: ledger, reporting days, snapshots (no ground truth of its own)."""

    def __init__(self, root: Path) -> None:
        self.ledger = [
            row for f in sorted((root / "transactions").rglob("*.csv")) for row in read(f)
        ]
        self.reporting = read(root / "branch_reporting_days.csv")
        self.snapshots = read(root / "inventory_snapshots.csv")


def make(config, root):
    generate_dataset(config, root)
    defects = tuple(InjectedDefect(**row) for row in read(root / INJECTED_FILE))
    return Dataset(root), Observed(root / DEFECTIVE_DIR), defects


@pytest.fixture(scope="module")
def config():
    return fixture_profile()


@pytest.fixture(scope="module")
def built(config, tmp_path_factory):
    root = tmp_path_factory.mktemp("defects")
    clean, observed, defects = make(config, root)
    return root, clean, observed, defects


def by_type(defects):
    result = {kind: [d for d in defects if d.defect_type == kind] for kind in DEFECT_TYPES}
    assert all(result.values()), "every defect type must be present"
    return result


def detected(config, root):
    return {i.key() for i in detect(config, root / DEFECTIVE_DIR, root)}


def test_defect_count_is_a_half_up_share_with_a_minimum_of_one():
    assert defect_count(0, 1000) == 0
    assert defect_count(10, 0) == 0
    assert defect_count(1, 1) == 1  # a non-zero rate injects at least one
    assert defect_count(1, 500) == 1  # 0.5 rounds up
    assert defect_count(5, 1000) == 5
    assert defect_count(2, 1749) == 3  # 3.498 rounds to 3
    assert defect_count(1000, 7) == 7
    assert defect_count(900, 3) == 3  # never more than the population


def test_every_defect_type_is_present_and_the_counts_follow_the_rates(config, built):
    root, clean, _observed, defects = built
    groups = by_type(defects)
    rows = len(clean.ledger)
    sales = sum(1 for r in clean.ledger if r["type"] == "sale")
    sale_days = {(r["branch_id"], r["business_date"]) for r in clean.ledger if r["type"] == "sale"}
    expected = {
        MISSING_AS_OF: defect_count(config.missing_as_of_permille, len(clean.snapshots)),
        VERY_OLD_AS_OF: defect_count(config.very_old_as_of_permille, len(clean.snapshots)),
        NEGATIVE_QUANTITY: defect_count(config.negative_quantity_permille, len(clean.snapshots)),
        DUPLICATE_TRANSACTION: defect_count(config.duplicate_permille, rows),
        FUTURE_DATE: defect_count(config.future_date_permille, rows),
        UNKNOWN_PRODUCT_CODE: defect_count(config.unknown_product_permille, rows),
        SALES_WITHOUT_REPORTING_RECORD: defect_count(
            config.missing_report_row_permille, len(sale_days)
        ),
        SPIKE: defect_count(config.spike_permille, sales),
        ZERO_SALES_GAP: defect_count(config.zero_gap_pair_permille, len(clean.assortment)),
        MISSING_LEAD_TIME: defect_count(
            config.missing_lead_time_permille, len(read(root / "product_suppliers.csv"))
        ),
    }
    for kind, count in expected.items():
        assert len(groups[kind]) == count, kind
    assert len(groups["branch_stops_reporting"]) == config.chains * config.silent_branches_per_chain
    assert len(groups["inconsistent_strength_unit"]) == defect_count(
        config.strength_unit_permille, len(read(root / "products.csv"))
    )


@pytest.mark.parametrize("seed", SEEDS)
def test_no_detector_finds_anything_on_clean_data(seed, tmp_path):
    cfg = fixture_profile(seed)
    generate(cfg, tmp_path)
    assert detect(cfg, tmp_path, tmp_path) == []


def test_no_detector_finds_anything_on_clean_data_of_a_bigger_dataset(tmp_path):
    cfg = bigger(7)
    generate(cfg, tmp_path)
    assert detect(cfg, tmp_path, tmp_path) == []


@pytest.mark.parametrize("seed", SEEDS)
def test_detected_issues_are_the_primary_issues_plus_the_listed_secondary_ones(seed, tmp_path):
    cfg = fixture_profile(seed)
    _clean, _observed, defects = make(cfg, tmp_path)
    assert detected(cfg, tmp_path) == expected_issues(defects)


def test_detected_issues_match_on_a_bigger_dataset(tmp_path):
    cfg = bigger(7)
    _clean, _observed, defects = make(cfg, tmp_path)
    assert {d.defect_type for d in defects} == set(DEFECT_TYPES)
    assert detected(cfg, tmp_path) == expected_issues(defects)


def test_the_secondary_issues_are_exactly_the_two_listed(config, built):
    root, _clean, _observed, defects = built
    primary = {d.key() for d in defects}
    secondary = detected(config, root) - primary
    assert {kind for kind, *_ in secondary} <= {
        SALES_WITHOUT_REPORTING_RECORD,
        "transaction_outside_assortment",
    }
    assert len(secondary) == len(by_type(defects)[FUTURE_DATE]) + len(
        by_type(defects)[UNKNOWN_PRODUCT_CODE]
    )


def test_the_issues_file_and_the_report_list_what_was_detected(config, built):
    root, _clean, _observed, defects = built
    issues = read(root / ISSUES_FILE)
    assert {
        (r["issue_type"], r["branch_id"], r["business_date"], r["product_id"]) for r in issues
    } == (expected_issues(defects))
    report = (root / REPORT_FILE).read_text(encoding="utf-8")
    assert f'"issues_total": {len(issues)}' in report
    assert set(Counter(r["issue_type"] for r in issues)) <= set(ISSUE_TYPES)


def test_the_clean_files_are_not_changed_by_the_injection(config, tmp_path):
    clean_only = generate(config, tmp_path / "clean")["files"]
    full = generate_dataset(config, tmp_path / "full")["files"]
    digest = {f["path"]: f["sha256"] for f in full}
    for entry in clean_only:
        assert digest[entry["path"]] == entry["sha256"], entry["path"]
    assert len(full) > len(clean_only)


def test_the_output_does_not_depend_on_the_chunk_size(config, tmp_path):
    a = generate_dataset(config, tmp_path / "one", chunk_size=1)
    b = generate_dataset(config, tmp_path / "many", chunk_size=100_000)
    assert a == b


def test_generating_twice_gives_the_same_defects(config, tmp_path):
    assert generate_dataset(config, tmp_path / "a") == generate_dataset(config, tmp_path / "b")


def test_a_different_seed_injects_different_defects(tmp_path):
    a = make(fixture_profile(1), tmp_path / "a")[2]
    b = make(fixture_profile(2), tmp_path / "b")[2]
    assert {d.key() for d in a} != {d.key() for d in b}


def test_returns_are_never_injected_and_no_return_is_left_without_a_reporting_record(built):
    _root, clean, observed, defects = built
    returns_clean = {r["external_ref"] for r in clean.ledger if r["type"] == "return"}
    returns_now = [r for r in observed.ledger if r["type"] == "return"]
    dropped = {
        w["external_ref"]
        for w in read(_root / "ground_truth" / "defect_withheld_rows.csv")
        if w["type"] == "return"
    }
    # none is added, changed or dropped, except by a branch that stopped reporting
    assert {r["external_ref"] for r in returns_now} == returns_clean - dropped
    assert all(
        w["reason"] == "branch_stops_reporting"
        for w in read(_root / "ground_truth" / "defect_withheld_rows.csv")
        if w["type"] == "return"
    )
    reported = {(r["branch_id"], r["business_date"]) for r in observed.reporting}
    assert all((r["branch_id"], r["business_date"]) in reported for r in returns_now)
    return_days = {
        (r["branch_id"], r["business_date"]) for r in clean.ledger if r["type"] == "return"
    }
    removed = {
        (d.branch_id, d.business_date) for d in by_type(defects)[SALES_WITHOUT_REPORTING_RECORD]
    }
    assert not removed & return_days  # a branch-day with a return is never picked (R1)


def test_a_removed_reporting_row_belongs_to_a_day_with_sales_and_never_the_last_day(config, built):
    _root, clean, observed, defects = built
    sale_days = {(r["branch_id"], r["business_date"]) for r in clean.ledger if r["type"] == "sale"}
    for d in by_type(defects)[SALES_WITHOUT_REPORTING_RECORD]:
        assert (d.branch_id, d.business_date) in sale_days
        assert d.business_date != config.period_end.isoformat()
        assert not [
            r
            for r in observed.reporting
            if (r["branch_id"], r["business_date"]) == (d.branch_id, d.business_date)
        ]


def test_a_stopped_branch_has_nothing_after_its_stop_date_and_a_fresh_enough_snapshot(
    config, built
):
    _root, clean, observed, defects = built
    reference = config.reference_time
    for d in by_type(defects)["branch_stops_reporting"]:
        stop = date.fromisoformat(d.business_date) - timedelta(days=1)
        rows = [r for r in observed.ledger if r["branch_id"] == d.branch_id]
        assert rows and max(r["business_date"] for r in rows) <= stop.isoformat()
        reports = [r["business_date"] for r in observed.reporting if r["branch_id"] == d.branch_id]
        assert max(reports) == stop.isoformat()
        assert (config.period_end - stop).days >= config.silent_gap_days
        snapshots = [s for s in observed.snapshots if s["branch_id"] == d.branch_id]
        assert {s["as_of"] for s in snapshots} == {snapshots[0]["as_of"]}
        assert reference - parse(snapshots[0]["as_of"]) <= timedelta(days=config.very_old_days)
        # what really happened is in the truth, with the reason
        truth = [
            w
            for w in read(built[0] / "ground_truth" / "defect_withheld_rows.csv")
            if w["branch_id"] == d.branch_id
        ]
        assert {w["reason"] for w in truth} == {"branch_stops_reporting"}
        assert {w["kind"] for w in truth} == {"transaction", "reporting_day"}
        assert len([r for r in clean.reporting if r["branch_id"] == d.branch_id]) == len(
            reports
        ) + len([w for w in truth if w["kind"] == "reporting_day"])


def test_a_zero_sales_gap_is_judged_against_the_truth(config, built):
    root, clean, observed, defects = built
    observed_refs = {r["external_ref"] for r in observed.ledger}
    withheld = [
        w
        for w in read(root / "ground_truth" / "defect_withheld_rows.csv")
        if w["reason"] == ZERO_SALES_GAP
    ]
    assert withheld and all(w["type"] == "sale" for w in withheld)
    clean_refs = {r["external_ref"] for r in clean.ledger}
    for w in withheld:
        assert w["external_ref"] in clean_refs
        assert w["external_ref"] not in observed_refs
    for d in by_type(defects)[ZERO_SALES_GAP]:
        days = sorted(
            w["business_date"]
            for w in withheld
            if (w["branch_id"], w["product_id"]) == (d.branch_id, d.product_id)
        )
        assert days[0] == d.business_date
        assert (
            date.fromisoformat(days[-1]) - date.fromisoformat(days[0])
        ).days < config.zero_gap_window_days


def test_a_quiet_pair_is_not_a_gap_when_the_truth_shows_no_sale(config, built):
    """Pairs with no sales in the truth are never reported, however long their quiet run is."""
    root, clean, _observed, defects = built
    sold = {(r["branch_id"], r["product_id"]) for r in clean.ledger if r["type"] == "sale"}
    quiet = set(clean.tier) - sold
    assert quiet, "the fixture has pairs that never sold"
    flagged = {(d.branch_id, d.product_id) for d in by_type(defects)[ZERO_SALES_GAP]}
    assert not quiet & flagged
    assert not quiet & {
        (b, p) for kind, b, _d, p in detected(config, root) if kind == ZERO_SALES_GAP
    }


def test_spikes_exceed_what_a_clean_sale_day_can_have(config, built):
    _root, clean, observed, defects = built
    clean_units = {
        r["external_ref"]: -int(r["quantity_delta"]) for r in clean.ledger if r["type"] == "sale"
    }
    now = {
        r["external_ref"]: -int(r["quantity_delta"]) for r in observed.ledger if r["type"] == "sale"
    }
    assert max(clean_units.values()) < config.spike_min_units
    for d in by_type(defects)[SPIKE]:
        assert now[d.row_ref] >= config.spike_min_units
        assert now[d.row_ref] >= clean_units[d.row_ref] * config.spike_factor


def test_duplicates_repeat_the_external_ref_and_some_are_identical(built):
    _root, _clean, observed, defects = built
    counts = Counter(r["external_ref"] for r in observed.ledger)
    for d in by_type(defects)[DUPLICATE_TRANSACTION]:
        assert counts[d.row_ref] == 2
    assert sum(1 for c in counts.values() if c > 1) == len(by_type(defects)[DUPLICATE_TRANSACTION])


def test_a_future_date_is_after_reference_time_and_the_clean_value_is_in_the_truth(config, built):
    _root, _clean, observed, defects = built
    rows = {r["external_ref"]: r for r in observed.ledger}
    for d in by_type(defects)[FUTURE_DATE]:
        assert parse(rows[d.row_ref]["occurred_at"]) > config.reference_time
        assert rows[d.row_ref]["business_date"] == d.business_date
        assert d.clean_value and d.defective_value


def test_unknown_product_codes_are_not_in_the_catalog(built):
    root, _clean, observed, defects = built
    known = {r["product_id"] for r in read(root / "products.csv")}
    for d in by_type(defects)[UNKNOWN_PRODUCT_CODE]:
        assert d.product_id not in known
    assert sum(1 for r in observed.ledger if r["product_id"] not in known) == len(
        by_type(defects)[UNKNOWN_PRODUCT_CODE]
    )


def test_snapshot_defects_do_not_overlap_and_touch_only_the_listed_field(config, built):
    _root, clean, observed, defects = built
    groups = by_type(defects)
    keys = [
        (d.branch_id, d.product_id)
        for kind in (MISSING_AS_OF, VERY_OLD_AS_OF, NEGATIVE_QUANTITY)
        for d in groups[kind]
    ]
    assert len(keys) == len(set(keys))  # one defect per snapshot
    now = {(s["branch_id"], s["product_id"]): s for s in observed.snapshots}
    for d in groups[MISSING_AS_OF]:
        assert now[(d.branch_id, d.product_id)]["as_of"] == ""
    for d in groups[NEGATIVE_QUANTITY]:
        assert int(now[(d.branch_id, d.product_id)]["quantity"]) < 0
    for d in groups[VERY_OLD_AS_OF]:
        assert parse(now[(d.branch_id, d.product_id)]["as_of"]) < config.reference_time - timedelta(
            days=config.very_old_days
        )
    assert all(int(s["quantity"]) >= 0 for s in clean.snapshots)


def test_the_missing_lead_time_is_empty_and_the_truth_keeps_the_value(built):
    root, _clean, _observed, defects = built
    now = read(root / DEFECTIVE_DIR / "product_suppliers.csv")
    empty = {r["product_id"] for r in now if r["lead_time_days"] == ""}
    assert empty == {d.product_id for d in by_type(defects)[MISSING_LEAD_TIME]}
    assert all(d.clean_value.isdigit() for d in by_type(defects)[MISSING_LEAD_TIME])


def test_equivalent_strength_units_are_not_flagged_and_a_unit_change_is(tmp_path):
    columns = "product_id,ingredient_id,strength_value,strength_unit\n"
    truth, data = tmp_path / "truth", tmp_path / "data"
    for folder in (truth, data):
        folder.mkdir()
    (truth / "product_ingredients.csv").write_text(
        columns + "p1,i1,500,mg\np2,i1,500,mg\np3,i1,5,mg\n", encoding="utf-8"
    )
    (data / "product_ingredients.csv").write_text(
        columns + "p1,i1,0.5,g\np2,i1,500,g\np3,i1,5,mg\n", encoding="utf-8"
    )
    issues = list(_strength_issues(data, truth))
    assert [i.product_id for i in issues] == ["p2"]  # 500 mg = 0.5 g is fine; 500 g is not


def test_the_clean_catalog_does_spell_some_strengths_in_another_unit(built):
    root, _clean, _observed, _defects = built
    units = Counter(r["strength_unit"] for r in read(root / "product_ingredients.csv"))
    assert units["g"] and units["mg"]  # so "equivalent units are not flagged" is really exercised


def test_with_every_rate_at_zero_nothing_is_injected(tmp_path):
    zero = {name: 0 for name in DEFECT_RATE_FIELDS}
    cfg = replace(fixture_profile(), silent_branches_per_chain=0, **zero)
    clean, observed, defects = make(cfg, tmp_path)
    assert defects == ()
    assert observed.ledger == clean.ledger and observed.snapshots == clean.snapshots
    assert observed.reporting == clean.reporting
    assert detect(cfg, tmp_path / DEFECTIVE_DIR, tmp_path) == []


def test_a_period_too_short_for_a_stopped_branch_is_a_clear_config_error(tmp_path):
    day = date(2026, 4, 5)
    short = replace(fixture_profile(), period_start=day, period_end=day + timedelta(days=2))
    with pytest.raises(ConfigError, match="too short"):
        generate_dataset(short, tmp_path)


# --- review fixes: M1 and m1 to m5, and the edge cases ------------------------------------------


def report_of(root):
    return json.loads((root / REPORT_FILE).read_text(encoding="utf-8"))


@pytest.mark.parametrize("seed", range(130, 140))
def test_detected_issues_are_the_expected_ones_over_many_seeds(seed, tmp_path):
    """Seed 135 once hid a spike: the pair lost most of its sales to a stopped branch."""
    cfg = fixture_profile(seed)
    _clean, _observed, defects = make(cfg, tmp_path)
    assert detected(cfg, tmp_path) == expected_issues(defects)


def test_a_spike_stays_visible_when_its_pair_loses_sales_to_a_stop_or_a_gap(tmp_path):
    cfg = fixture_profile(135)
    clean, observed, defects = make(cfg, tmp_path)
    spikes = [d for d in defects if d.defect_type == SPIKE]
    assert spikes
    largest = {}
    for r in clean.ledger:
        if r["type"] == "sale":
            key = (r["branch_id"], r["product_id"])
            largest[key] = max(largest.get(key, 0), -int(r["quantity_delta"]))
    now = {r["external_ref"]: r for r in observed.ledger}
    for d in spikes:
        injected = -int(now[d.row_ref]["quantity_delta"])
        assert injected >= SPIKE_RATIO * largest[(d.branch_id, d.product_id)] + 1
    assert detected(cfg, tmp_path) == expected_issues(defects)


def test_a_spike_pair_still_has_enough_sales_after_the_stop_and_the_gap(built):
    _root, _clean, observed, defects = built
    counts = Counter(
        (r["branch_id"], r["product_id"]) for r in observed.ledger if r["type"] == "sale"
    )
    for d in by_type(defects)[SPIKE]:
        assert counts[(d.branch_id, d.product_id)] >= SPIKE_MIN_PAIR_SALES - 1


def test_row_level_defects_never_share_a_row(built):
    _root, _clean, _observed, defects = built
    kinds = (FUTURE_DATE, UNKNOWN_PRODUCT_CODE, DUPLICATE_TRANSACTION, SPIKE)
    refs = [d.row_ref for d in defects if d.defect_type in kinds]
    assert len(refs) == len(set(refs))


def test_every_ground_truth_reference_exists_in_the_clean_data(built):
    root, clean, _observed, defects = built
    refs = {r["external_ref"] for r in clean.ledger}
    pairs = {f"{b}/{p}" for b, p in clean.tier}
    products = {r["product_id"] for r in read(root / "products.csv")}
    row_kinds = (FUTURE_DATE, UNKNOWN_PRODUCT_CODE, DUPLICATE_TRANSACTION, SPIKE)
    pair_kinds = (MISSING_AS_OF, VERY_OLD_AS_OF, NEGATIVE_QUANTITY, ZERO_SALES_GAP)
    for d in defects:
        if d.defect_type in row_kinds:
            assert d.row_ref in refs, d
        elif d.defect_type in pair_kinds:
            assert d.row_ref in pairs, d
        elif d.defect_type in (MISSING_LEAD_TIME, "inconsistent_strength_unit"):
            assert d.row_ref.split("/")[0] in products, d
    for w in read(root / "ground_truth" / "defect_withheld_rows.csv"):
        if w["kind"] == "transaction":
            assert w["external_ref"] in refs


@pytest.mark.parametrize("identical", [0, 1000])
def test_both_duplicate_variants_repeat_the_reference_and_keep_the_relations(identical, tmp_path):
    cfg = replace(fixture_profile(), duplicate_permille=100, duplicate_identical_permille=identical)
    _clean, observed, defects = make(cfg, tmp_path)
    assert len([d for d in defects if d.defect_type == DUPLICATE_TRANSACTION]) > 50
    by_ref = {}
    for r in observed.ledger:
        by_ref.setdefault(r["external_ref"], []).append(r)
    copies = [rows for rows in by_ref.values() if len(rows) > 1]
    assert copies and all(len(rows) == 2 for rows in copies)
    for first, second in copies:
        if identical:
            assert first == second
        else:  # a re-delivery: only the receipt time differs, and it is not earlier
            assert {k for k in first if first[k] != second[k]} <= {"recorded_at"}
            assert parse(second["recorded_at"]) >= parse(first["recorded_at"])
    assert detected(cfg, tmp_path) == expected_issues(defects)


def test_nothing_is_recorded_after_reference_time_even_when_it_is_close_to_the_last_report(
    tmp_path,
):
    """A re-delivery is one hour later; it is held at reference_time and never after it (R3)."""
    base = fixture_profile()
    cfg = replace(
        base,
        reference_time=base.reference_time - timedelta(days=2),  # end of period_end + 3 days
        duplicate_permille=1000,
        duplicate_identical_permille=0,
        future_date_permille=0,
        unknown_product_permille=0,
        spike_permille=0,
    )
    _clean, observed, defects = make(cfg, tmp_path)
    assert any(d.defect_type == DUPLICATE_TRANSACTION for d in defects)
    assert all(parse(r["recorded_at"]) <= cfg.reference_time for r in observed.ledger)
    assert detected(cfg, tmp_path) == expected_issues(defects)


def test_the_default_rates_on_the_fixture_inject_what_they_ask_for(built):
    root, _clean, _observed, _defects = built
    report = report_of(root)
    assert report["configured_by_type"] == report["injected_by_type"]
    assert report["issues_total"] == len(read(root / ISSUES_FILE))


def test_the_report_shows_when_fewer_defects_than_asked_could_be_injected(tmp_path):
    cfg = replace(fixture_profile(), **{name: 1000 for name in DEFECT_RATE_FIELDS})
    _clean, _observed, defects = make(cfg, tmp_path)
    report = report_of(tmp_path)
    asked, got = report["configured_by_type"], report["injected_by_type"]
    assert [k for k in DEFECT_TYPES if asked[k] > got[k]], "some defect has too few eligible rows"
    assert all(asked[k] >= got[k] for k in DEFECT_TYPES)
    assert detected(cfg, tmp_path) == expected_issues(defects)  # still consistent at the maximum


def test_a_branch_already_silent_in_the_clean_data_is_not_chosen_again(tmp_path):
    silent = (("branch-01-01", date(2026, 4, 3)), ("branch-01-02", date(2026, 4, 3)))
    cfg = replace(fixture_profile(), silent_branches=silent)
    _clean, _observed, defects = make(cfg, tmp_path)
    stopped = {d.branch_id for d in defects if d.defect_type == "branch_stops_reporting"}
    assert stopped.isdisjoint({b for b, _ in silent})
    assert "branch-01-03" not in stopped  # one reporting branch is always left in the chain
    assert expected_issues(defects) <= detected(cfg, tmp_path)


def test_with_zero_issues_the_issues_file_is_empty_and_the_report_says_so(tmp_path):
    cfg = replace(
        fixture_profile(), silent_branches_per_chain=0, **{n: 0 for n in DEFECT_RATE_FIELDS}
    )
    make(cfg, tmp_path)
    assert read(tmp_path / ISSUES_FILE) == []
    report = report_of(tmp_path)
    assert report["issues_total"] == 0
    assert set(report["injected_by_type"].values()) == {0}


def test_a_tiny_dataset_still_injects_and_detects_consistently(tmp_path):
    tiny = replace(
        fixture_profile(),
        chains=1,
        products_per_chain=10,
        ingredients=10,
        suppliers_per_chain=1,
        branches_min=2,
        branches_max=2,
    )
    _clean, _observed, defects = make(tiny, tmp_path)
    assert detected(tiny, tmp_path) == expected_issues(defects)
    assert {d.defect_type for d in defects} >= {MISSING_LEAD_TIME, "branch_stops_reporting"}


@pytest.mark.parametrize("rate", [100, 300, 1000])
def test_spikes_are_found_at_any_spike_rate_and_a_pair_has_at_most_one(rate, tmp_path):
    """Several spikes in one pair raised its median and hid them (review N1)."""
    cfg = replace(fixture_profile(), spike_permille=rate)
    _clean, _observed, defects = make(cfg, tmp_path)
    spikes = [d for d in defects if d.defect_type == SPIKE]
    assert len(spikes) > 5
    assert len({(d.branch_id, d.product_id) for d in spikes}) == len(spikes)
    assert detected(cfg, tmp_path) == expected_issues(defects)


def test_the_spike_report_shows_the_pairs_that_could_not_take_one(tmp_path):
    cfg = replace(fixture_profile(), spike_permille=1000)
    make(cfg, tmp_path)
    report = report_of(tmp_path)
    assert report["configured_by_type"][SPIKE] > report["injected_by_type"][SPIKE] > 0


@pytest.mark.parametrize("seed", [1, 2, 135])
def test_spikes_are_found_on_a_bigger_dataset_at_a_high_rate(seed, tmp_path):
    cfg = replace(bigger(seed), spike_permille=50)
    _clean, _observed, defects = make(cfg, tmp_path)
    assert detected(cfg, tmp_path) == expected_issues(defects)


def test_the_detector_and_the_injector_use_the_spike_min_units_parameter(tmp_path):
    """The threshold belongs to the defect, not to the simulator (review of the spike detector)."""
    cfg = replace(fixture_profile(), spike_min_units=45)
    clean, observed, defects = make(cfg, tmp_path)
    now = {r["external_ref"]: -int(r["quantity_delta"]) for r in observed.ledger}
    spikes = [d for d in defects if d.defect_type == SPIKE]
    assert spikes and all(now[d.row_ref] >= 45 for d in spikes)
    assert detected(cfg, tmp_path) == expected_issues(defects)
    assert max(-int(r["quantity_delta"]) for r in clean.ledger if r["type"] == "sale") < 45


def test_a_reported_zero_sales_day_a_day_without_a_report_and_sales_without_a_report_differ(
    config, built
):
    """Q23: the three cases are told apart in the output, never mixed up, each one present."""
    root, _clean, observed, defects = built
    reported = {(r["branch_id"], r["business_date"]) for r in observed.reporting}
    with_sales = {
        (r["branch_id"], r["business_date"])
        for r in observed.ledger
        if r["type"] in ("sale", "return")
    }
    days = [
        (b, (config.period_start + timedelta(days=i)).isoformat())
        for b in sorted({r["branch_id"] for r in observed.reporting})
        for i in range((config.period_end - config.period_start).days + 1)
    ]
    zero_sales = {k for k in days if k in reported and k not in with_sales}
    no_report = {k for k in days if k not in reported and k not in with_sales}
    sales_without_report = {k for k in days if k not in reported and k in with_sales}
    assert zero_sales and no_report and sales_without_report
    assert not (zero_sales & no_report or zero_sales & sales_without_report)
    assert not no_report & sales_without_report
    # a day without a report and without sales is a stopped branch, and only that
    stops = {
        d.branch_id: date.fromisoformat(d.business_date) - timedelta(days=1)
        for d in by_type(defects)["branch_stops_reporting"]
    }
    assert {b for b, _ in no_report} == set(stops)
    assert all(date.fromisoformat(day) > stops[b] for b, day in no_report)
    # sales without a reporting record are the injected ones, and the detector finds the same
    injected = {
        (d.branch_id, d.business_date) for d in by_type(defects)[SALES_WITHOUT_REPORTING_RECORD]
    }
    assert sales_without_report == injected
    found = {
        (kind_branch, day)
        for kind, kind_branch, day, _ in detected(config, root)
        if kind == SALES_WITHOUT_REPORTING_RECORD and day <= config.period_end.isoformat()
    }
    assert found == injected
