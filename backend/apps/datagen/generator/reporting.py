"""Business calendar, reporting days and receipt times (ADR-0009, ADR-0011, plan section 4.5).

A business date is a local calendar day in ``Africa/Cairo``. Its timestamp anchor is 12:00 local
time (``occurred_at``); the anchor says which date a daily record belongs to, not when anything
happened. ``recorded_at`` is always after the end of the business day. All times are UTC.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .config import GeneratorConfig, business_day_end_utc
from .rng import make_rng, randint

SOURCE = "synthetic"


def iso_z(moment: datetime) -> str:
    """UTC ISO 8601 with a ``Z`` suffix and whole seconds (plan section 4.2)."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Calendar:
    """Every business date of the period with its noon anchor and its end, in UTC."""

    days: tuple[date, ...]
    noon: dict[date, datetime]
    end: dict[date, datetime]

    @classmethod
    def build(cls, config: GeneratorConfig) -> Calendar:
        zone = ZoneInfo(config.timezone)
        count = (config.period_end - config.period_start).days + 1
        days = tuple(config.period_start + timedelta(days=i) for i in range(count))
        noon = {day: datetime.combine(day, time(12), tzinfo=zone).astimezone(UTC) for day in days}
        end = {day: business_day_end_utc(day, config.timezone) for day in days}
        return cls(days, noon, end)


@dataclass(frozen=True)
class ReportDay:
    """One reported branch-day: ADR-0009 fields; one submission per day in this plan."""

    business_date: date
    received_at: datetime  # first and last receipt (submission_count is 1)
    late: bool


def report_schedule(
    config: GeneratorConfig, calendar: Calendar, branch_id: str
) -> dict[date, ReportDay]:
    """Receipt time of the sales report of every business date of a branch.

    Most reports arrive shortly after the end of the day; ``late_report_permille`` of them arrive
    1 to 3 days after it. A late report keeps its ``business_date``; only the receipt time moves.
    """
    result: dict[date, ReportDay] = {}
    late_low, late_high = config.late_delay_days
    for day in calendar.days:
        rng = make_rng(config.seed, "report", branch_id, day.isoformat())
        late = randint(rng, 1, 1000) <= config.late_report_permille
        if late:
            minutes = randint(rng, late_low * 24 * 60, late_high * 24 * 60)
        else:
            minutes = randint(rng, *config.normal_report_minutes)
        result[day] = ReportDay(day, calendar.end[day] + timedelta(minutes=minutes), late)
    return result
