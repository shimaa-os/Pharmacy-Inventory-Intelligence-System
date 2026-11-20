"""Defect injector (plan sections 4.6 and 6).

The clean dataset is generated and tested first; this module then reads the clean files and writes
a defective copy under ``defective/``. The clean files are never changed. Only one branch ledger is
held in memory at a time; the work is done in three streaming passes over the clean ledger:

1. statistics (which branch-days have sales or returns, the sale days of every pair);
2. eligibility (the rows a row-level defect may touch, as arrays of row numbers);
3. writing (drop, change or duplicate the chosen rows).

Every defect has one primary issue. The clean values behind each defect and the rows that were
withheld go to the ground truth (``ground_truth/injected_defects.csv`` and
``ground_truth/defect_withheld_rows.csv``), so that detectors can be checked against the truth.

The counts are exact: ``max(1, round_half_up(rate x population))`` for a non-zero rate, so a defect
is present at its configured rate also in the small fixture.
"""

from __future__ import annotations

from array import array
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .branch import LEDGER_COLUMNS, REPORTING_DAY_COLUMNS, SNAPSHOT_COLUMNS, WITHHELD_COLUMNS
from .config import ConfigError, GeneratorConfig
from .csvio import CsvSink, read_header, read_rows
from .reporting import Calendar, iso_z
from .rng import below, make_rng, randint, round_half_up_div, sample_indices

DEFECTIVE_DIR = "defective"
INJECTED_FILE = "ground_truth/injected_defects.csv"
WITHHELD_FILE = "ground_truth/defect_withheld_rows.csv"
INJECTED_COLUMNS = (
    "defect_type",
    "branch_id",
    "business_date",
    "product_id",
    "row_ref",
    "clean_value",
    "defective_value",
)

MISSING_AS_OF = "missing_as_of"
VERY_OLD_AS_OF = "very_old_as_of"
NEGATIVE_QUANTITY = "negative_quantity"
DUPLICATE_TRANSACTION = "duplicate_transaction"
FUTURE_DATE = "future_date"
UNKNOWN_PRODUCT_CODE = "unknown_product_code"
SALES_WITHOUT_REPORTING_RECORD = "sales_without_reporting_record"
BRANCH_STOPS_REPORTING = "branch_stops_reporting"
SPIKE = "spike"
ZERO_SALES_GAP = "zero_sales_gap"
MISSING_LEAD_TIME = "missing_lead_time"
INCONSISTENT_STRENGTH_UNIT = "inconsistent_strength_unit"
# A secondary issue: a transaction whose branch does not carry the product (ADR-0011 decision 10).
TRANSACTION_OUTSIDE_ASSORTMENT = "transaction_outside_assortment"

DEFECT_TYPES = (
    MISSING_AS_OF,
    VERY_OLD_AS_OF,
    NEGATIVE_QUANTITY,
    DUPLICATE_TRANSACTION,
    FUTURE_DATE,
    UNKNOWN_PRODUCT_CODE,
    SALES_WITHOUT_REPORTING_RECORD,
    BRANCH_STOPS_REPORTING,
    SPIKE,
    ZERO_SALES_GAP,
    MISSING_LEAD_TIME,
    INCONSISTENT_STRENGTH_UNIT,
)

# A spike needs a pair that sells often enough to have an average to stand out from.
SPIKE_MIN_PAIR_SALES = 5
# The detector flags a sale of at least ``spike_min_units`` units that is at least this many
# times the median of its pair. A spike is injected above this ratio times the pair's largest clean
# sale, so the median (never above that largest sale) cannot hide it.
SPIKE_RATIO = 5
FUTURE_MAX_DAYS = 30  # a future date is 1 to this many days after the local date of reference_time
VERY_OLD_EXTRA_DAYS = 30  # a very old as_of is the limit plus 1 to this many days
NEGATIVE_MAX_UNITS = 20
UNKNOWN_PRODUCT_PREFIX = "prod-99-"
STRENGTH_FLIP = {"mg": "g", "g": "mg", "mcg": "mg", "ml": "mg"}  # value kept, unit changed

(
    _REF,
    _CHAIN,
    _BRANCH,
    _PRODUCT,
    _TYPE,
    _DELTA,
    _RETURNED,
    _RESTOCKED,
    _DATE,
    _OCCURRED,
    _RECORDED,
) = range(11)
assert LEDGER_COLUMNS[_TYPE] == "type" and LEDGER_COLUMNS[_RECORDED] == "recorded_at"
_SNAP_QUANTITY, _SNAP_AS_OF, _SNAP_RECEIVED = 3, 4, 5
assert (
    SNAPSHOT_COLUMNS[_SNAP_AS_OF] == "as_of" and SNAPSHOT_COLUMNS[_SNAP_RECEIVED] == "received_at"
)

TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


@dataclass(frozen=True)
class InjectedDefect:
    defect_type: str
    branch_id: str
    business_date: str
    product_id: str
    row_ref: str
    clean_value: str
    defective_value: str

    def key(self) -> tuple[str, str, str, str]:
        """The identity of the primary issue a detector raises for this defect."""
        return (self.defect_type, self.branch_id, self.business_date, self.product_id)


@dataclass(frozen=True)
class InjectionResult:
    files: tuple[CsvSink, ...]  # every finished file written by the injector
    defects: tuple[InjectedDefect, ...]
    requested: dict[str, int]  # per defect type: the count the rates asked for (may exceed defects)


def expected_issues(defects: tuple[InjectedDefect, ...]) -> set[tuple[str, str, str, str]]:
    """The primary issues plus the listed secondary ones (plan section 6, "one defect, one issue").

    - a future date falls on a day without a reporting row: also "sale or return without a
      reporting record";
    - an unknown product code is not in the branch assortment: also "outside the assortment".
    """
    result: set[tuple[str, str, str, str]] = set()
    for defect in defects:
        result.add(defect.key())
        if defect.defect_type == FUTURE_DATE:
            result.add((SALES_WITHOUT_REPORTING_RECORD, defect.branch_id, defect.business_date, ""))
        elif defect.defect_type == UNKNOWN_PRODUCT_CODE:
            result.add(
                (
                    TRANSACTION_OUTSIDE_ASSORTMENT,
                    defect.branch_id,
                    defect.business_date,
                    defect.product_id,
                )
            )
    return result


def defect_count(rate_permille: int, population: int) -> int:
    """Number of defects: half-up share of the population, at least one for a non-zero rate."""
    if rate_permille == 0 or population == 0:
        return 0
    return min(population, max(1, round_half_up_div(rate_permille * population, 1000)))


def _pick(seed: int, name: str, pool, count: int, taken: set[int]):
    """``count`` distinct members of ``pool`` that are not in ``taken`` (which grows)."""
    rng = make_rng(seed, "defect", name)
    count = min(count, len(pool))
    order = sample_indices(rng, len(pool), min(len(pool), count + len(taken)))
    chosen: list[int] = []
    for position in order:
        if len(chosen) == count:
            break
        member = pool[position]
        if member not in taken:
            taken.add(member)
            chosen.append(member)
    return chosen, rng


def inject(config: GeneratorConfig, root: Path, chunk_size: int) -> InjectionResult:
    """Read the clean dataset in ``root`` and write the defective copy and its ground truth."""
    return _Injector(config, root, chunk_size).run()


class _Injector:
    def __init__(self, config: GeneratorConfig, root: Path, chunk_size: int) -> None:
        self.config = config
        self.root = root
        self.out = root / DEFECTIVE_DIR
        self.chunk_size = chunk_size
        self.calendar = Calendar.build(config)
        self.day_no = {day.isoformat(): i for i, day in enumerate(self.calendar.days)}
        self.last_day = self.calendar.days[-1].isoformat()
        self.local_reference = config.reference_time.astimezone(ZoneInfo(config.timezone)).date()
        self.files: list[CsvSink] = []
        self.defects: list[InjectedDefect] = []
        self.withheld: list[tuple] = []
        self.requested: dict[str, int] = {}
        self.ledger_files = sorted((root / "transactions").rglob("*.csv"))

    # ------------------------------------------------------------------ helpers

    def sink(self, stack: ExitStack, relative: str, columns) -> CsvSink:
        result = CsvSink(stack, self.out / relative, columns, self.chunk_size)
        self.files.append(result)
        return result

    def log(self, defect_type, branch, day, product, ref, clean, defective) -> None:
        self.defects.append(
            InjectedDefect(defect_type, branch, day, product, ref, str(clean), str(defective))
        )

    def rate_count(self, field: str, population: int) -> int:
        return defect_count(getattr(self.config, field), population)

    # ------------------------------------------------------------------ the run

    def run(self) -> InjectionResult:
        self.branches = list(read_rows(self.root / "branches.csv"))
        self.reporting = list(read_rows(self.root / "branch_reporting_days.csv"))
        self.pick_silent_branches()
        self.scan_statistics()
        self.pick_missing_report_days()
        self.pick_zero_gaps()
        self.scan_eligibility()
        self.pick_row_defects()
        with ExitStack() as stack:
            self.write_ledgers()
            self.write_reporting_days(stack)
            self.write_snapshots(stack)
            self.write_reference_files(stack)
            self.write_ground_truth(stack)
        self.defects.sort(
            key=lambda d: (d.defect_type, d.branch_id, d.business_date, d.product_id, d.row_ref)
        )
        return InjectionResult(tuple(self.files), tuple(self.defects), dict(self.requested))

    # ------------------------------------------------------------------ decisions

    def pick_silent_branches(self) -> None:
        """Branches that stop reporting, with the last date they reported (the stop date).

        The stop date leaves at least ``silent_gap_days`` unreported days before the end of the
        period, and the snapshot of the branch is not older than ``very_old_days`` at
        ``reference_time``, so the stopped branch is not also a "very old as_of" case.
        """
        config = self.config
        last = self.calendar.days[-1]
        candidates = [
            day
            for day in self.calendar.days
            if (last - day).days >= config.silent_gap_days
            and config.reference_time - self.calendar.end[day]
            <= timedelta(days=config.very_old_days)
        ]
        by_chain: dict[str, list[str]] = {}
        for _id, chain_id, _name in self.branches:
            by_chain.setdefault(chain_id, []).append(_id)
        self.stops: dict[str, str] = {}
        if config.silent_branches_per_chain and not candidates:
            raise ConfigError(
                "no stop date leaves silent_gap_days unreported days and a snapshot not older "
                "than very_old_days; the period is too short for the branch-stops-reporting defect"
            )
        already_silent = {branch for branch, _ in config.silent_branches}
        self.requested[BRANCH_STOPS_REPORTING] = config.silent_branches_per_chain * len(by_chain)
        for chain_id in sorted(by_chain):
            # a branch that is already silent in the clean data is not chosen again, and one
            # reporting branch is always left
            ids = sorted(b for b in by_chain[chain_id] if b not in already_silent)
            count = min(config.silent_branches_per_chain, max(0, len(ids) - 1))
            rng = make_rng(config.seed, "defect", "silent-branch", chain_id)
            for position in sample_indices(rng, len(ids), count):
                self.stops[ids[position]] = candidates[below(rng, len(candidates))].isoformat()

    def scan_statistics(self) -> None:
        self.sale_days: dict[str, set[str]] = {}
        self.return_days: dict[str, set[str]] = {}
        self.pair_sale_days: dict[tuple[str, str], array] = {}
        self.pair_max_units: dict[tuple[str, str], int] = {}
        self.total_rows = 0
        self.sale_rows = 0
        for path in self.ledger_files:
            for row in read_rows(path):
                self.total_rows += 1
                kind = row[_TYPE]
                if kind == "sale":
                    self.sale_rows += 1
                    self.sale_days.setdefault(row[_BRANCH], set()).add(row[_DATE])
                    pair = (row[_BRANCH], row[_PRODUCT])
                    self.pair_sale_days.setdefault(pair, array("H")).append(self.day_no[row[_DATE]])
                    units = -int(row[_DELTA])
                    if units > self.pair_max_units.get(pair, 0):
                        self.pair_max_units[pair] = units
                elif kind == "return":
                    self.return_days.setdefault(row[_BRANCH], set()).add(row[_DATE])

    def pick_missing_report_days(self) -> None:
        """Branch-days whose reporting row is removed (R1): sales, no returns, not the last day."""
        population = sum(len(days) for days in self.sale_days.values())
        candidates = sorted(
            (branch, day)
            for branch, days in self.sale_days.items()
            if branch not in self.stops
            for day in days - self.return_days.get(branch, set())
            if day != self.last_day
        )
        requested = self.rate_count("missing_report_row_permille", population)
        self.requested[SALES_WITHOUT_REPORTING_RECORD] = requested
        count = min(requested, len(candidates))
        rng = make_rng(self.config.seed, "defect", "missing-report-row")
        self.removed = {candidates[i] for i in sample_indices(rng, len(candidates), count)}
        self.removed_no: dict[str, set[int]] = {}
        for branch, day in self.removed:
            self.removed_no.setdefault(branch, set()).add(self.day_no[day])

    def pick_zero_gaps(self) -> None:
        """Pairs whose sales are withheld over a window of days while the branch reports."""
        pairs_in_assortment = sum(1 for _ in read_rows(self.root / "assortment.csv"))
        wanted = self.rate_count("zero_gap_pair_permille", pairs_in_assortment)
        self.requested[ZERO_SALES_GAP] = wanted
        pairs = sorted(self.pair_sale_days)
        rng = make_rng(self.config.seed, "defect", "zero-gap")
        window = self.config.zero_gap_window_days
        days = len(self.calendar.days)
        self.gaps: dict[tuple[str, str], tuple[int, int]] = {}
        for position in sample_indices(rng, len(pairs), len(pairs)):
            if len(self.gaps) >= wanted:
                break
            pair = pairs[position]
            if pair[0] in self.stops:
                continue
            sold = sorted(set(self.pair_sale_days[pair]))
            blocked = self.removed_no.get(pair[0], set())
            starts = [
                s
                for s in range(days - window + 1)
                if not any(s <= x < s + window for x in blocked)
                and any(s <= x < s + window for x in sold)
            ]
            if starts:
                start = starts[below(rng, len(starts))]
                self.gaps[pair] = (start, start + window - 1)

    def dropped_reason(self, branch: str, day: str, kind: str, product: str) -> str | None:
        """Why the clean row is not in the defective ledger, or None when it stays."""
        stop = self.stops.get(branch)
        if stop is not None and day > stop:
            return BRANCH_STOPS_REPORTING
        gap = self.gaps.get((branch, product))
        if gap is not None and kind == "sale" and gap[0] <= self.day_no[day] <= gap[1]:
            return ZERO_SALES_GAP
        return None

    def observed_sales(self, pair: tuple[str, str]) -> int:
        """Sale rows of the pair that stay in the defective ledger (a stop or a gap drops some)."""
        stop = self.stops.get(pair[0])
        last = self.day_no[stop] if stop is not None else None
        gap = self.gaps.get(pair)
        return sum(
            1
            for day in self.pair_sale_days[pair]
            if (last is None or day <= last) and not (gap is not None and gap[0] <= day <= gap[1])
        )

    def scan_eligibility(self) -> None:
        """Rows a row-level defect may touch: they stay, and are not on a day without a report.

        A spike needs a pair that still sells often enough *in the defective data* to have an
        average to stand out from (the sales a stop or a gap drops do not count).
        """
        self.any_rows = array("q")
        self.eligible_sales = array("q")
        self.spike_rows = array("q")
        spike_pairs = {
            pair
            for pair in self.pair_sale_days
            if self.observed_sales(pair) >= SPIKE_MIN_PAIR_SALES
        }
        # At most one spike per pair, so that spikes cannot raise the median that is the
        # reference of the detector: one eligible sale row per pair, chosen at random (reservoir).
        spike_rng = make_rng(self.config.seed, "defect", "spike-row")
        spike_row_of: dict[tuple[str, str], tuple[int, int]] = {}
        number = 0
        for path in self.ledger_files:
            for row in read_rows(path):
                branch, day, kind, product = row[_BRANCH], row[_DATE], row[_TYPE], row[_PRODUCT]
                if (
                    self.dropped_reason(branch, day, kind, product) is None
                    and (branch, day) not in self.removed
                ):
                    self.any_rows.append(number)
                    if kind == "sale":
                        self.eligible_sales.append(number)
                    if kind == "sale" and (branch, product) in spike_pairs:
                        _, seen = spike_row_of.get((branch, product), (number, 0))
                        seen += 1
                        if below(spike_rng, seen) == 0:  # keep this row with probability 1/seen
                            spike_row_of[(branch, product)] = (number, seen)
                        else:
                            spike_row_of[(branch, product)] = (
                                spike_row_of[(branch, product)][0],
                                seen,
                            )
                number += 1
        self.spike_rows.extend(sorted(row for row, _ in spike_row_of.values()))

    def pick_row_defects(self) -> None:
        """Choose distinct ledger rows for the row-level defects (one defect per row)."""
        config = self.config
        taken: set[int] = set()
        rows = self.total_rows
        self.requested[FUTURE_DATE] = self.rate_count("future_date_permille", rows)
        self.requested[UNKNOWN_PRODUCT_CODE] = self.rate_count("unknown_product_permille", rows)
        self.requested[DUPLICATE_TRANSACTION] = self.rate_count("duplicate_permille", rows)
        self.requested[SPIKE] = self.rate_count("spike_permille", self.sale_rows)
        chosen, rng = _pick(
            config.seed, "future-date", self.eligible_sales, self.requested[FUTURE_DATE], taken
        )
        self.future = {
            number: (
                self.local_reference + timedelta(days=randint(rng, 1, FUTURE_MAX_DAYS))
            ).isoformat()
            for number in chosen
        }
        chosen, _ = _pick(
            config.seed, "unknown-product", self.any_rows, self.requested[UNKNOWN_PRODUCT_CODE],
            taken,
        )  # fmt: skip
        self.unknown = {
            number: f"{UNKNOWN_PRODUCT_PREFIX}{i:04d}" for i, number in enumerate(chosen, start=1)
        }
        chosen, rng = _pick(
            config.seed, "duplicate", self.any_rows, self.requested[DUPLICATE_TRANSACTION], taken
        )
        self.duplicate = {
            number: below(rng, 1000) < config.duplicate_identical_permille for number in chosen
        }
        chosen, _ = _pick(config.seed, "spike", self.spike_rows, self.requested[SPIKE], taken)
        self.spike = set(chosen)

    # ------------------------------------------------------------------ writing

    def write_ledgers(self) -> None:
        config = self.config
        self.stopped_quantity: dict[tuple[str, str], int] = {}
        gap_first: dict[tuple[str, str], tuple[str, int]] = {}
        floor = config.spike_min_units
        number = 0
        for path in self.ledger_files:
            with ExitStack() as stack:
                sink = self.sink(stack, path.relative_to(self.root).as_posix(), LEDGER_COLUMNS)
                for row in read_rows(path):
                    index = number
                    number += 1
                    branch, day, kind, product = row[_BRANCH], row[_DATE], row[_TYPE], row[_PRODUCT]
                    reason = self.dropped_reason(branch, day, kind, product)
                    if reason is not None:
                        self.withheld.append(
                            ("transaction", reason, row[_REF], row[_CHAIN], branch, product, day,
                             kind, row[_DELTA], row[_RETURNED], row[_RESTOCKED], row[_RECORDED])
                        )  # fmt: skip
                        if reason == ZERO_SALES_GAP:
                            first, count = gap_first.get((branch, product), (day, 0))
                            gap_first[(branch, product)] = (min(first, day), count + 1)
                        continue
                    if branch in self.stops:
                        pair = (branch, product)
                        self.stopped_quantity[pair] = self.stopped_quantity.get(pair, 0) + int(
                            row[_DELTA]
                        )
                    clean = list(row)
                    ref = row[_REF]
                    if index in self.future:
                        new_day = self.future[index]
                        row[_DATE] = new_day
                        row[_OCCURRED] = iso_z(
                            datetime.combine(
                                datetime.strptime(new_day, "%Y-%m-%d").date(),
                                time(12),
                                tzinfo=ZoneInfo(config.timezone),
                            )
                        )
                        self.log(FUTURE_DATE, branch, new_day, product, ref,
                                 f"{day} {clean[_OCCURRED]}",
                                 f"{new_day} {row[_OCCURRED]}")  # fmt: skip
                    elif index in self.unknown:
                        row[_PRODUCT] = self.unknown[index]
                        self.log(UNKNOWN_PRODUCT_CODE, branch, day, row[_PRODUCT], ref,
                                 product, row[_PRODUCT])  # fmt: skip
                    elif index in self.spike:
                        sold = -int(row[_DELTA])
                        high = SPIKE_RATIO * self.pair_max_units[(branch, product)] + 1
                        row[_DELTA] = str(-max(sold * config.spike_factor, floor, high))
                        self.log(SPIKE, branch, day, product, ref, sold, -int(row[_DELTA]))
                    sink.write([row])
                    if index in self.duplicate:
                        copy = list(row)
                        if not self.duplicate[index]:  # a re-delivery: same reference, later time
                            moment = datetime.strptime(row[_RECORDED], TIME_FORMAT).replace(
                                tzinfo=UTC
                            ) + timedelta(hours=1)
                            # never after reference_time: nothing is received after it (R3)
                            copy[_RECORDED] = iso_z(min(moment, config.reference_time))
                        sink.write([copy])
                        self.log(DUPLICATE_TRANSACTION, branch, day, product, ref, "1 row",
                                 "identical copy" if self.duplicate[index]
                                 else "re-delivery")  # fmt: skip
        for (branch, product), (first, count) in gap_first.items():
            self.log(ZERO_SALES_GAP, branch, first, product, f"{branch}/{product}",
                     f"{count} sale rows", "withheld")  # fmt: skip

    def write_reporting_days(self, stack: ExitStack) -> None:
        sink = self.sink(stack, "branch_reporting_days.csv", REPORTING_DAY_COLUMNS)
        kept = []
        for row in self.reporting:
            chain, branch, day = row[0], row[1], row[2]
            stop = self.stops.get(branch)
            if stop is not None and day > stop:
                self.withheld.append(
                    ("reporting_day", BRANCH_STOPS_REPORTING, "", chain, branch, "", day,
                     "", "", "", "", row[4])
                )  # fmt: skip
            elif (branch, day) in self.removed:
                self.withheld.append(
                    ("reporting_day", SALES_WITHOUT_REPORTING_RECORD, "", chain, branch, "", day,
                     "", "", "", "", row[4])
                )  # fmt: skip
                self.log(SALES_WITHOUT_REPORTING_RECORD, branch, day, "", f"{branch}/{day}",
                         f"first_received_at {row[3]}", "no reporting row")  # fmt: skip
            else:
                kept.append(row)
        sink.write(kept)
        days = self.calendar.days
        for branch, stop in sorted(self.stops.items()):
            following = days[self.day_no[stop] + 1].isoformat()
            self.log(BRANCH_STOPS_REPORTING, branch, following, "", branch,
                     f"reports through {self.last_day}", f"last report {stop}")  # fmt: skip
        self.reported_end = {
            row[1]: row for row in kept if row[2] == self.stops.get(row[1])
        }  # the last report of a stopped branch

    def write_snapshots(self, stack: ExitStack) -> None:
        config = self.config
        sink = self.sink(stack, "inventory_snapshots.csv", SNAPSHOT_COLUMNS)
        rows = list(read_rows(self.root / "inventory_snapshots.csv"))
        for row in rows:  # a stopped branch: the snapshot is the last it sent
            stop = self.stops.get(row[1])
            if stop is not None:
                last_report = self.reported_end[row[1]]
                row[_SNAP_QUANTITY] = str(self.stopped_quantity.get((row[1], row[2]), 0))
                row[_SNAP_AS_OF] = iso_z(self.calendar.end[self.calendar.days[self.day_no[stop]]])
                row[_SNAP_RECEIVED] = last_report[4]
        pool = [i for i, row in enumerate(rows) if row[1] not in self.stops]
        taken: set[int] = set()
        picks = {}
        for name, field in (
            (MISSING_AS_OF, "missing_as_of_permille"),
            (VERY_OLD_AS_OF, "very_old_as_of_permille"),
            (NEGATIVE_QUANTITY, "negative_quantity_permille"),
        ):
            self.requested[name] = self.rate_count(field, len(rows))
            picks[name] = _pick(config.seed, name, pool, self.requested[name], taken)
        for index in picks[MISSING_AS_OF][0]:
            row = rows[index]
            self.log(MISSING_AS_OF, row[1], "", row[2], f"{row[1]}/{row[2]}", row[_SNAP_AS_OF], "")
            row[_SNAP_AS_OF] = ""
        chosen, rng = picks[VERY_OLD_AS_OF]
        for index in chosen:
            row = rows[index]
            old = config.reference_time - timedelta(
                days=config.very_old_days + randint(rng, 1, VERY_OLD_EXTRA_DAYS)
            )
            self.log(VERY_OLD_AS_OF, row[1], iso_z(old)[:10], row[2], f"{row[1]}/{row[2]}",
                     row[_SNAP_AS_OF], iso_z(old))  # fmt: skip
            row[_SNAP_AS_OF] = iso_z(old)
        chosen, rng = picks[NEGATIVE_QUANTITY]
        for index in chosen:
            row = rows[index]
            value = -randint(rng, 1, NEGATIVE_MAX_UNITS)
            self.log(NEGATIVE_QUANTITY, row[1], "", row[2], f"{row[1]}/{row[2]}",
                     row[_SNAP_QUANTITY], value)  # fmt: skip
            row[_SNAP_QUANTITY] = str(value)
        sink.write(rows)

    def write_reference_files(self, stack: ExitStack) -> None:
        config = self.config
        for name in ("chains", "branches", "ingredients", "products", "suppliers", "assortment"):
            path = self.root / f"{name}.csv"
            self.sink(stack, path.name, read_header(path)).write(read_rows(path))

        path = self.root / "product_suppliers.csv"
        rows = list(read_rows(path))
        self.requested[MISSING_LEAD_TIME] = self.rate_count("missing_lead_time_permille", len(rows))
        chosen, _ = _pick(
            config.seed, MISSING_LEAD_TIME, range(len(rows)), self.requested[MISSING_LEAD_TIME],
            set(),
        )  # fmt: skip
        for index in chosen:
            product, supplier, lead = rows[index]
            self.log(MISSING_LEAD_TIME, "", "", product, f"{product}/{supplier}", lead, "")
            rows[index][2] = ""
        self.sink(stack, path.name, read_header(path)).write(rows)

        path = self.root / "product_ingredients.csv"
        rows = list(read_rows(path))
        first_of: dict[str, int] = {}
        for index, row in enumerate(rows):
            first_of.setdefault(row[0], index)
        products = len(list(read_rows(self.root / "products.csv")))
        pool = sorted(first_of.values())
        self.requested[INCONSISTENT_STRENGTH_UNIT] = self.rate_count(
            "strength_unit_permille", products
        )
        chosen, _ = _pick(
            config.seed, INCONSISTENT_STRENGTH_UNIT, pool,
            self.requested[INCONSISTENT_STRENGTH_UNIT], set(),
        )  # fmt: skip
        for index in chosen:
            product, ingredient, value, unit = rows[index]
            new_unit = STRENGTH_FLIP[unit]
            self.log(INCONSISTENT_STRENGTH_UNIT, "", "", product, f"{product}/{ingredient}",
                     f"{value} {unit}", f"{value} {new_unit}")  # fmt: skip
            rows[index][3] = new_unit
        self.sink(stack, path.name, read_header(path)).write(rows)

    def write_ground_truth(self, stack: ExitStack) -> None:
        injected = CsvSink(stack, self.root / INJECTED_FILE, INJECTED_COLUMNS, self.chunk_size)
        withheld = CsvSink(stack, self.root / WITHHELD_FILE, WITHHELD_COLUMNS, self.chunk_size)
        self.files.extend((injected, withheld))
        self.defects.sort(
            key=lambda d: (d.defect_type, d.branch_id, d.business_date, d.product_id, d.row_ref)
        )
        injected.write(
            (d.defect_type, d.branch_id, d.business_date, d.product_id, d.row_ref, d.clean_value,
             d.defective_value)
            for d in self.defects
        )  # fmt: skip
        withheld.write(
            sorted(
                self.withheld,
                key=lambda r: tuple(str(v) for v in (r[1], r[4], r[6], r[5], r[7], r[2])),
            )
        )
