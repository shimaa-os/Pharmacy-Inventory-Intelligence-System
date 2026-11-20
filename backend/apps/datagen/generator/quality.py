"""Detectors, the data-quality issues stream and the report (plan section 6).

A detector reads a dataset directory and raises issues. The detectors that need the truth (the
zero-sales gap and the strength units) are test oracles: they compare the observed data with the
clean dataset, which the real system never has. Every detector must raise nothing on clean data.

An issue is identified by ``(issue_type, branch_id, business_date, product_id)``; ``detail`` is for
people. The identity of every injected defect is the same tuple (``InjectedDefect.key``).
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from .config import GeneratorConfig
from .csvio import CsvSink, WrittenFile, read_rows
from .defects import (
    _BRANCH,
    _DATE,
    _DELTA,
    _OCCURRED,
    _PRODUCT,
    _REF,
    _TYPE,
    BRANCH_STOPS_REPORTING,
    DEFECT_TYPES,
    DUPLICATE_TRANSACTION,
    FUTURE_DATE,
    INCONSISTENT_STRENGTH_UNIT,
    MISSING_AS_OF,
    MISSING_LEAD_TIME,
    NEGATIVE_QUANTITY,
    SALES_WITHOUT_REPORTING_RECORD,
    SPIKE,
    SPIKE_RATIO,
    TRANSACTION_OUTSIDE_ASSORTMENT,
    UNKNOWN_PRODUCT_CODE,
    VERY_OLD_AS_OF,
    ZERO_SALES_GAP,
    InjectedDefect,
)
from .reporting import Calendar, iso_z
from .units import normalize_strength

ISSUES_FILE = "data_quality_issues.csv"
REPORT_FILE = "data_quality_report.json"
ISSUE_COLUMNS = ("issue_type", "branch_id", "business_date", "product_id", "detail")
ISSUE_TYPES = (*DEFECT_TYPES, TRANSACTION_OUTSIDE_ASSORTMENT)


@dataclass(frozen=True, order=True)
class Issue:
    issue_type: str
    branch_id: str
    business_date: str
    product_id: str
    detail: str = ""

    def key(self) -> tuple[str, str, str, str]:
        return (self.issue_type, self.branch_id, self.business_date, self.product_id)


def _ledger_files(root: Path) -> list[Path]:
    return sorted((root / "transactions").rglob("*.csv"))


def _snapshot_issues(config: GeneratorConfig, data: Path) -> Iterator[Issue]:
    too_old = iso_z(config.reference_time - timedelta(days=config.very_old_days))
    for row in read_rows(data / "inventory_snapshots.csv"):
        branch, product, quantity, as_of = row[1], row[2], row[3], row[4]
        if as_of == "":
            yield Issue(MISSING_AS_OF, branch, "", product, "as_of is empty")
        elif as_of < too_old:
            yield Issue(VERY_OLD_AS_OF, branch, as_of[:10], product, f"as_of {as_of}")
        if int(quantity) < 0:
            yield Issue(NEGATIVE_QUANTITY, branch, "", product, f"quantity {quantity}")


def _reported_days(data: Path) -> dict[str, set[str]]:
    reported: dict[str, set[str]] = defaultdict(set)
    for row in read_rows(data / "branch_reporting_days.csv"):
        reported[row[1]].add(row[2])
    return reported


def _ledger_issues(config: GeneratorConfig, data: Path) -> Iterator[Issue]:
    products = {row[0] for row in read_rows(data / "products.csv")}
    carried = {(row[1], row[2]) for row in read_rows(data / "assortment.csv")}
    reported = _reported_days(data)
    reference = iso_z(config.reference_time)
    floor = config.spike_min_units
    for path in _ledger_files(data):
        seen: set[str] = set()
        unreported: set[tuple[str, str]] = set()
        sales: dict[str, list[int]] = defaultdict(list)
        rows = list(read_rows(path))
        for row in rows:
            branch, product, day, kind = row[_BRANCH], row[_PRODUCT], row[_DATE], row[_TYPE]
            if row[_REF] in seen:
                yield Issue(DUPLICATE_TRANSACTION, branch, day, product, row[_REF])
            seen.add(row[_REF])
            if product not in products:
                yield Issue(UNKNOWN_PRODUCT_CODE, branch, day, product, "not in the catalog")
            if (branch, product) not in carried:
                yield Issue(TRANSACTION_OUTSIDE_ASSORTMENT, branch, day, product, row[_REF])
            if row[_OCCURRED] > reference:
                yield Issue(FUTURE_DATE, branch, day, product, f"occurred_at {row[_OCCURRED]}")
            if kind in ("sale", "return") and day not in reported[branch]:
                unreported.add((branch, day))
            if kind == "sale":
                sales[product].append(-int(row[_DELTA]))
        for branch, day in sorted(unreported):
            yield Issue(SALES_WITHOUT_REPORTING_RECORD, branch, day, "", "no reporting row")
        medians = {p: sorted(units)[(len(units) - 1) // 2] for p, units in sales.items()}
        for row in rows:
            if row[_TYPE] != "sale":
                continue
            units = -int(row[_DELTA])
            if units >= floor and units >= SPIKE_RATIO * medians[row[_PRODUCT]]:
                yield Issue(SPIKE, row[_BRANCH], row[_DATE], row[_PRODUCT], f"{units} units")


def _stopped_branch_issues(config: GeneratorConfig, data: Path) -> Iterator[Issue]:
    """A branch with no report for ``silent_gap_days`` business days that a late report could not
    still fill: only days that ended before ``reference_time`` minus the longest delay count."""
    calendar = Calendar.build(config)
    cutoff = config.reference_time - timedelta(days=config.late_delay_days[1])
    counted = [day for day in calendar.days if calendar.end[day] <= cutoff]
    reported = _reported_days(data)
    branches = sorted(row[0] for row in read_rows(data / "branches.csv"))
    for branch in branches:
        days = reported.get(branch, set())
        last = max(days) if days else ""
        after = [day for day in counted if day.isoformat() > last]
        if len(after) >= config.silent_gap_days:
            yield Issue(
                BRANCH_STOPS_REPORTING, branch, after[0].isoformat(), "", f"{len(after)} days"
            )


def _supplier_issues(data: Path) -> Iterator[Issue]:
    for product, supplier, lead in read_rows(data / "product_suppliers.csv"):
        if lead == "":
            yield Issue(MISSING_LEAD_TIME, "", "", product, f"supplier {supplier}")


def _strengths(root: Path) -> dict[tuple[str, str], tuple[Decimal, str]]:
    return {
        (product, ingredient): normalize_strength(Decimal(value), unit)
        for product, ingredient, value, unit in read_rows(root / "product_ingredients.csv")
    }


def _strength_issues(data: Path, truth: Path) -> Iterator[Issue]:
    """Oracle: the normalized strength differs from the clean catalog (500 mg and 0.5 g agree)."""
    expected = _strengths(truth)
    for key, observed in sorted(_strengths(data).items()):
        if observed != expected[key]:
            yield Issue(INCONSISTENT_STRENGTH_UNIT, "", "", key[0], f"ingredient {key[1]}")


def _zero_gap_issues(data: Path, truth: Path) -> Iterator[Issue]:
    """Oracle: a clean sale row of a reported day that is missing from the observed ledger."""
    reported = _reported_days(data)
    for clean_path in _ledger_files(truth):
        observed_path = data / clean_path.relative_to(truth)
        observed = {row[_REF] for row in read_rows(observed_path)}
        missing: dict[tuple[str, str], list[str]] = defaultdict(list)
        for row in read_rows(clean_path):
            branch, day = row[_BRANCH], row[_DATE]
            if row[_TYPE] == "sale" and row[_REF] not in observed and day in reported[branch]:
                missing[(branch, row[_PRODUCT])].append(day)
        for (branch, product), days in sorted(missing.items()):
            yield Issue(ZERO_SALES_GAP, branch, min(days), product, f"{len(days)} sale rows")


def detect(config: GeneratorConfig, data: Path, truth: Path) -> list[Issue]:
    """All issues of the dataset in ``data``; ``truth`` is the clean dataset for the oracles."""
    issues = [
        *_snapshot_issues(config, data),
        *_ledger_issues(config, data),
        *_stopped_branch_issues(config, data),
        *_supplier_issues(data),
        *_strength_issues(data, truth),
        *_zero_gap_issues(data, truth),
    ]
    return sorted(set(issues))


def build_report(
    config: GeneratorConfig,
    issues: list[Issue],
    defects: tuple[InjectedDefect, ...],
    requested: dict[str, int],
) -> dict[str, object]:
    detected = {kind: 0 for kind in ISSUE_TYPES}
    for issue in issues:
        detected[issue.issue_type] += 1
    injected = {kind: 0 for kind in DEFECT_TYPES}
    for defect in defects:
        injected[defect.defect_type] += 1
    return {
        "schema_version": 1,
        "profile": config.profile,
        # what the rates asked for; it can exceed "injected_by_type" when there are not enough
        # eligible rows (small datasets, very high rates)
        "configured_by_type": {kind: requested.get(kind, 0) for kind in DEFECT_TYPES},
        "issues_total": len(issues),
        "issues_by_type": detected,
        "injected_by_type": injected,
    }


def write_quality(
    config: GeneratorConfig,
    data: Path,
    root: Path,
    defects: tuple[InjectedDefect, ...],
    requested: dict[str, int],
    out: Path,
    chunk_size: int,
) -> list[CsvSink | WrittenFile]:
    """Detect the issues of ``data`` and write the issues stream and the report into ``out``.

    The manifest lists the report with its number of issues as ``rows`` (it is JSON, not CSV).
    """
    issues = detect(config, data, root)
    with ExitStack() as stack:
        sink = CsvSink(stack, out / ISSUES_FILE, ISSUE_COLUMNS, chunk_size)
        sink.write(
            (i.issue_type, i.branch_id, i.business_date, i.product_id, i.detail) for i in issues
        )
    report = out / REPORT_FILE
    text = (
        json.dumps(build_report(config, issues, defects, requested), indent=2, sort_keys=True)
        + "\n"
    )
    with report.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return [sink, WrittenFile(report, len(issues))]


__all__ = ["ISSUES_FILE", "Issue", "REPORT_FILE", "detect", "write_quality"]
