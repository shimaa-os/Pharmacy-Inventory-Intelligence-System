"""Everything one branch produces: ledger, reporting days, snapshots and the ground truth.

A branch is built in one piece (the unit of streaming: only one branch is held in memory), from
independent per-pair simulations and the branch's report schedule.

What is observed and what is withheld (plan section 4.5):

- a silent branch (the "branch stops reporting" mechanism) has no row of any type, no reporting
  day and no snapshot update after its last reported date;
- a row whose ``recorded_at`` is after ``reference_time`` is not written (it was not received yet);
- the ``sale`` and ``return`` rows of a business date are recorded when that day's report is
  received; ``receipt`` and ``adjustment`` rows have their own time (R2);
- a business date whose report arrives after ``reference_time`` is "not reported" at that time.

Withheld rows go to the ground truth with the reason, so that nothing is lost for the tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from .assortment import AssortmentRow
from .catalog import Branch
from .config import TIERS, ConfigError, GeneratorConfig
from .reporting import SOURCE, Calendar, ReportDay, iso_z, report_schedule
from .simulation import TYPE_ORDER, LedgerEvent, simulate_pair

LEDGER_COLUMNS = (
    "external_ref",
    "chain_id",
    "branch_id",
    "product_id",
    "type",
    "quantity_delta",
    "returned_units",
    "restocked_units",
    "business_date",
    "occurred_at",
    "recorded_at",
)
REPORTING_DAY_COLUMNS = (
    "chain_id",
    "branch_id",
    "business_date",
    "first_received_at",
    "last_received_at",
    "submission_count",
    "source",
)
SNAPSHOT_COLUMNS = (
    "chain_id",
    "branch_id",
    "product_id",
    "quantity",
    "as_of",
    "received_at",
    "source",
)
LOST_DEMAND_COLUMNS = ("chain_id", "branch_id", "product_id", "business_date", "lost_units")
WITHHELD_COLUMNS = (
    "kind",
    "reason",
    "external_ref",
    "chain_id",
    "branch_id",
    "product_id",
    "business_date",
    "type",
    "quantity_delta",
    "returned_units",
    "restocked_units",
    "recorded_at",
)

NOT_YET_RECEIVED = "not_yet_received"
BRANCH_SILENT = "branch_silent"


@dataclass
class BranchOutput:
    ledger: list[tuple] = field(default_factory=list)
    reporting_days: list[tuple] = field(default_factory=list)
    snapshots: list[tuple] = field(default_factory=list)
    lost_demand: list[tuple] = field(default_factory=list)
    withheld: list[tuple] = field(default_factory=list)


def external_ref(branch_id: str, product_id: str, day: date, kind: str) -> str:
    return f"{branch_id}/{product_id}/{day.isoformat()}/{kind}"


def build_branch(
    config: GeneratorConfig,
    calendar: Calendar,
    branch: Branch,
    pairs: list[AssortmentRow],
    product_index: dict[str, int],
    lead_times: dict[str, int],
    last_reported: date | None,
) -> BranchOutput:
    """Build one branch. ``pairs`` are its assortment rows in product order."""
    out = BranchOutput()
    reference = config.reference_time

    def silent(day: date) -> bool:
        return last_reported is not None and day > last_reported

    schedule = report_schedule(config, calendar, branch.branch_id)
    received: dict[date, ReportDay] = {}
    for day in calendar.days:
        report = schedule[day]
        if silent(day) or report.received_at > reference:
            reason = BRANCH_SILENT if silent(day) else NOT_YET_RECEIVED
            out.withheld.append(
                (
                    "reporting_day", reason, "", branch.chain_id, branch.branch_id, "",
                    day.isoformat(), "", "", "", "", iso_z(report.received_at),
                )
            )  # fmt: skip
            continue
        received[day] = report
        stamp = iso_z(report.received_at)
        out.reporting_days.append(
            (branch.chain_id, branch.branch_id, day.isoformat(), stamp, stamp, 1, SOURCE)
        )

    if not received:
        raise ConfigError(
            f"no sales report of branch {branch.branch_id} was received before reference_time "
            f"({iso_z(reference)}); reference_time must leave room for the first reports "
            "(the default is the end of period_end plus 5 days)"
        )

    last_day = max(received)
    keyed: list[tuple[date, int, int, tuple]] = []
    for pair in pairs:
        simulation = simulate_pair(
            config,
            calendar,
            branch.branch_id,
            pair.product_id,
            TIERS.index(pair.tier),
            lead_times.get(pair.product_id),
        )
        quantity = 0
        for event in simulation.events:
            recorded_at = _recorded_at(schedule, event)
            row = _ledger_row(calendar, branch, pair.product_id, event, recorded_at)
            if silent(event.business_date):
                out.withheld.append(_withheld_transaction(BRANCH_SILENT, row))
            elif recorded_at > reference:
                out.withheld.append(_withheld_transaction(NOT_YET_RECEIVED, row))
            else:
                sort_key = (
                    event.business_date,
                    product_index[pair.product_id],
                    TYPE_ORDER[event.type],
                )
                keyed.append((*sort_key, row))
                quantity += event.quantity_delta
        for lost in simulation.lost_demand:
            out.lost_demand.append(
                (
                    branch.chain_id,
                    branch.branch_id,
                    pair.product_id,
                    lost.business_date.isoformat(),
                    lost.lost_units,
                )
            )
        out.snapshots.append(
            (
                branch.chain_id,
                branch.branch_id,
                pair.product_id,
                quantity,
                iso_z(calendar.end[last_day]),
                iso_z(received[last_day].received_at),
                SOURCE,
            )
        )

    keyed.sort(key=lambda item: item[:3])
    out.ledger = [item[3] for item in keyed]
    return out


def _recorded_at(schedule: dict[date, ReportDay], event: LedgerEvent) -> datetime:
    """When the system receives the event: its own time, or the receipt of that day's report."""
    if event.own_recorded_at is not None:
        return event.own_recorded_at
    return schedule[event.business_date].received_at


def _ledger_row(
    calendar: Calendar, branch: Branch, product_id: str, event: LedgerEvent, recorded_at: datetime
) -> tuple:
    """A row in the LEDGER_COLUMNS layout."""
    return (
        external_ref(branch.branch_id, product_id, event.business_date, event.type),
        branch.chain_id,
        branch.branch_id,
        product_id,
        event.type,
        event.quantity_delta,
        "" if event.returned_units is None else event.returned_units,
        "" if event.restocked_units is None else event.restocked_units,
        event.business_date.isoformat(),
        iso_z(calendar.noon[event.business_date]),
        iso_z(recorded_at),
    )


def _withheld_transaction(reason: str, row: tuple) -> tuple:
    """A ledger row in the WITHHELD_COLUMNS layout."""
    ref, chain, branch, product, kind, delta, returned, restocked, day, _occurred, recorded = row
    return (
        "transaction", reason, ref, chain, branch, product, day, kind, delta, returned, restocked,
        recorded,
    )  # fmt: skip
