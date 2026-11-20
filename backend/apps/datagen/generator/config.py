"""Configuration and size profiles of the synthetic data generator (plan sections 4.2, 4.8).

Everything here is a configurable synthetic parameter, not a business rule. The generator never
reads the system clock: all time values come from the configuration.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .units import NAME_SPACE

SCHEMA_VERSION = 1
TIMEZONE = "Africa/Cairo"
TIERS = ("core", "regular", "tail")

# Margin after the end of ``period_end`` used for the default ``reference_time``. A proposal: the
# longest late report is 3 days (plan section 4.5), so 5 days leaves a margin for normal arrival.
REFERENCE_MARGIN_DAYS = 5

FIXTURE_SEED = 20260401
DEMO_SEED = 20260501


class ConfigError(ValueError):
    """The generator configuration is invalid."""


def day_start_utc(day: date, tz_name: str = TIMEZONE) -> datetime:
    """The UTC instant at which the local calendar day ``day`` starts.

    Local midnight can be missing (DST starts at 00:00) or occur twice (DST ends at 24:00).
    The later of the two readings is the real start of the day in both cases, so 2026-04-24
    lasts 23 hours and 2026-10-29 lasts 25 hours.
    """
    first = datetime.combine(day, time(0), tzinfo=ZoneInfo(tz_name))
    return max(first.astimezone(UTC), first.replace(fold=1).astimezone(UTC))


def business_day_end_utc(day: date, tz_name: str = TIMEZONE) -> datetime:
    """The UTC instant at which the business date ``day`` ends (the start of the next day)."""
    return day_start_utc(day + timedelta(days=1), tz_name)


def default_reference_time(period_end: date, tz_name: str = TIMEZONE) -> datetime:
    """End of the business day of ``period_end`` plus ``REFERENCE_MARGIN_DAYS`` (UTC)."""
    return business_day_end_utc(period_end, tz_name) + timedelta(days=REFERENCE_MARGIN_DAYS)


@dataclass(frozen=True)
class GeneratorConfig:
    """All inputs of a generator run. Shares are integers in permille (1000 = 100%)."""

    profile: str
    seed: int
    period_start: date  # inclusive
    period_end: date  # inclusive
    reference_time: datetime  # timezone-aware, UTC
    chains: int
    branches_min: int
    branches_max: int
    products_per_chain: int
    ingredients: int
    suppliers_per_chain: int
    compound_permille: int = 100  # share of product groups with 2 or 3 ingredients
    group_size_max: int = 4  # products per structured group: 1 to this value
    alt_unit_spelling_permille: int = 100  # mg strengths written in g (same normalized value)
    tier_product_permille: tuple[int, int, int] = (200, 500, 300)  # core, regular, tail
    tier_branch_permille: tuple[int, int, int] = (1000, 600, 200)  # branches per tier
    timezone: str = TIMEZONE
    # --- Daily simulation (plan section 5): configurable synthetic defaults, not business rules.
    sale_probability_permille: tuple[int, int, int] = (300, 170, 50)  # core, regular, tail
    sale_units_mean_x10: tuple[int, int, int] = (40, 25, 15)  # mean units on a sale day, times 10
    max_units_per_sale_day: int = 30
    return_probability_permille: int = 20  # of sale days
    return_max_lag_days: int = 14
    restockable_permille: int = 700  # share of returned units that can be restocked (ADR-0011)
    review_interval_days: tuple[int, int] = (14, 28)  # replenishment review, random per pair
    # Extra cover on top of the review interval and the lead time, in days of average demand.
    order_cover_days: tuple[int, int] = (10, 35)
    missed_order_permille: int = 100  # a review that places no order
    opening_cover_days: tuple[int, int] = (5, 40)  # opening stock, in days of average demand
    lead_time_days: tuple[int, int] = (2, 10)  # supplier lead time, used when none is given
    # --- Reporting (plan section 4.5).
    late_report_permille: int = 30  # reported branch-days that arrive late
    late_delay_days: tuple[int, int] = (1, 3)  # a late report arrives this long after the day ends
    normal_report_minutes: tuple[int, int] = (30, 360)  # report receipt, after the end of the day
    # Own recorded_at of receipt and adjustment rows, minutes after the end of their business day.
    own_record_minutes: tuple[int, int] = (30, 360)
    # A silent branch (the "branch stops reporting" mechanism): (branch_id, last_reported_date).
    # Nothing is observed after that date; what really happened goes to the ground truth.
    silent_branches: tuple[tuple[str, date], ...] = ()
    # --- Defects (plan section 6): configurable synthetic defaults, not business rules. Rates are
    # permille of their population; a non-zero rate injects at least one defect.
    missing_as_of_permille: int = 10  # of snapshots
    very_old_as_of_permille: int = 20  # of snapshots
    negative_quantity_permille: int = 5  # of snapshots
    duplicate_permille: int = 2  # of ledger rows
    future_date_permille: int = 1  # of ledger rows
    unknown_product_permille: int = 1  # of ledger rows
    missing_report_row_permille: int = 5  # of branch-days with sales
    spike_permille: int = 1  # of sale rows
    zero_gap_pair_permille: int = 10  # of assortment pairs
    missing_lead_time_permille: int = 100  # of product_suppliers
    strength_unit_permille: int = 10  # of products
    silent_branches_per_chain: int = 1  # branches that stop reporting, per chain
    very_old_days: int = 30  # a snapshot as_of older than this is "very old"
    silent_gap_days: int = 5  # days without a report that make a branch "stopped"
    spike_factor: int = 10  # units of a spiked sale row are multiplied by this
    # A sale of at least this many units can be a spike: the detector flags it and the
    # injector never injects less. It must be above ``max_units_per_sale_day``, so a clean
    # sale is never taken for a spike.
    spike_min_units: int = 31
    zero_gap_window_days: int = 14  # sales of a pair are withheld over this many days
    duplicate_identical_permille: int = 500  # of duplicates: the identical row, not a re-delivery

    def __post_init__(self) -> None:
        problems = validate(self)
        if problems:
            raise ConfigError("; ".join(problems))


def validate(config: GeneratorConfig) -> list[str]:
    """Every validation problem of ``config`` (an empty list when it is valid)."""
    problems: list[str] = []
    if not config.profile:
        problems.append("profile must not be empty")
    if config.period_start > config.period_end:
        problems.append("period_start must not be after period_end (the period is inclusive)")
    if config.reference_time.tzinfo is None or config.reference_time.utcoffset() != timedelta(0):
        problems.append("reference_time must be timezone-aware and in UTC")
    else:
        try:
            if config.reference_time < business_day_end_utc(config.period_end, config.timezone):
                problems.append("reference_time must not be before the end of period_end")
        except (ZoneInfoNotFoundError, ValueError) as error:  # an unknown time zone name
            problems.append(f"time zone {config.timezone!r} cannot be used: {error}")
    for name in ("chains", "products_per_chain", "suppliers_per_chain", "group_size_max"):
        if getattr(config, name) < 1:
            problems.append(f"{name} must be at least 1")
    if config.branches_min < 1 or config.branches_max < config.branches_min:
        problems.append("branches_min must be at least 1 and not above branches_max")
    if config.ingredients < 3:
        problems.append("ingredients must be at least 3 (a compound product has up to 3)")
    if config.ingredients + config.products_per_chain > NAME_SPACE // 2:
        problems.append(
            f"ingredients plus products_per_chain must not exceed {NAME_SPACE // 2} "
            "(the synthetic name space)"
        )
    for name in ("compound_permille", "alt_unit_spelling_permille"):
        if not 0 <= getattr(config, name) <= 1000:
            problems.append(f"{name} must be between 0 and 1000")
    if len(config.tier_product_permille) != 3 or any(p < 0 for p in config.tier_product_permille):
        problems.append("tier_product_permille needs three non-negative shares")
    elif sum(config.tier_product_permille) != 1000:
        problems.append("tier_product_permille must add up to 1000")
    if len(config.tier_branch_permille) != 3 or any(
        not 1 <= p <= 1000 for p in config.tier_branch_permille
    ):
        problems.append("tier_branch_permille needs three shares between 1 and 1000")
    problems.extend(_validate_simulation(config))
    return problems


def _validate_simulation(config: GeneratorConfig) -> list[str]:
    problems: list[str] = []
    probability = config.sale_probability_permille
    if len(probability) != 3 or any(not 1 <= v <= 1000 for v in probability):
        problems.append("sale_probability_permille needs three values between 1 and 1000")
    mean_x10 = config.sale_units_mean_x10
    if len(mean_x10) != 3 or any(not 10 <= v <= 300 for v in mean_x10):
        problems.append(
            "sale_units_mean_x10 needs three values between 10 and 300 (a mean of at least 1 unit)"
        )
    if config.max_units_per_sale_day < 1:
        problems.append("max_units_per_sale_day must be at least 1")
    for name in ("return_probability_permille", "restockable_permille", "missed_order_permille",
                 "late_report_permille"):  # fmt: skip
        if not 0 <= getattr(config, name) <= 1000:
            problems.append(f"{name} must be between 0 and 1000")
    if config.return_max_lag_days < 0:
        problems.append("return_max_lag_days must not be negative")
    for name in ("review_interval_days", "order_cover_days", "opening_cover_days",
                 "lead_time_days", "late_delay_days"):  # fmt: skip
        low, high = getattr(config, name)
        if not 1 <= low <= high:
            problems.append(f"{name} must be a range of positive days, low not above high")
    for name in ("normal_report_minutes", "own_record_minutes"):
        low, high = getattr(config, name)
        if not 1 <= low <= high < 24 * 60:
            problems.append(f"{name} must be a range inside one day")
    problems.extend(_validate_defects(config))
    seen: set[str] = set()
    for branch_id, last_day in config.silent_branches:
        if branch_id in seen:
            problems.append(f"silent branch {branch_id!r} is listed twice")
        seen.add(branch_id)
        if not config.period_start <= last_day < config.period_end:
            problems.append(
                f"silent branch {branch_id!r}: the last reported date must be inside the period "
                "and before period_end"
            )
    return problems


DEFECT_RATE_FIELDS = (
    "missing_as_of_permille",
    "very_old_as_of_permille",
    "negative_quantity_permille",
    "duplicate_permille",
    "future_date_permille",
    "unknown_product_permille",
    "missing_report_row_permille",
    "spike_permille",
    "zero_gap_pair_permille",
    "missing_lead_time_permille",
    "strength_unit_permille",
    "duplicate_identical_permille",
)


def _reference_margin(config: GeneratorConfig) -> timedelta:
    """Time from the end of ``period_end`` to ``reference_time``; zero when either input is
    invalid (a naive time or an unknown time zone), which other checks already report."""
    try:
        return config.reference_time - business_day_end_utc(config.period_end, config.timezone)
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        return timedelta(0)


def _validate_defects(config: GeneratorConfig) -> list[str]:
    problems: list[str] = []
    for name in DEFECT_RATE_FIELDS:
        if not 0 <= getattr(config, name) <= 1000:
            problems.append(f"{name} must be between 0 and 1000")
    if config.silent_branches_per_chain < 0:
        problems.append("silent_branches_per_chain must not be negative")
    if config.very_old_days < 1:
        problems.append("very_old_days must be at least 1")
    elif _reference_margin(config) > timedelta(days=config.very_old_days):
        problems.append(
            "very_old_days must not be shorter than the time between the end of period_end and "
            "reference_time, or every normal snapshot would count as very old"
        )
    if config.silent_gap_days <= config.late_delay_days[1]:
        problems.append(
            "silent_gap_days must be larger than the longest late-report delay (late_delay_days), "
            "so that a late report is never taken for a branch that stopped reporting"
        )
    if config.spike_factor < 2:
        problems.append("spike_factor must be at least 2")
    if config.spike_min_units <= config.max_units_per_sale_day:
        problems.append(
            "spike_min_units must be above max_units_per_sale_day, so that a clean sale "
            "is never taken for a spike"
        )
    if config.zero_gap_window_days < 2:
        problems.append("zero_gap_window_days must be at least 2")
    return problems


def _canonical_value(value: object) -> object:
    if isinstance(value, datetime):
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, tuple):
        return [_canonical_value(item) for item in value]
    return value


def canonical_config(config: GeneratorConfig) -> dict[str, object]:
    """JSON-ready form of the configuration, with a fixed spelling of dates and times."""
    return {name: _canonical_value(getattr(config, name)) for name in config.__dataclass_fields__}


def config_digest(config: GeneratorConfig) -> str:
    """SHA-256 of the canonical configuration (plan section 4.4)."""
    text = json.dumps(
        canonical_config(config), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fixture_profile(seed: int = FIXTURE_SEED) -> GeneratorConfig:
    """Small seeded test fixture: 2 chains x 3 branches x 40 products per chain, April 2026."""
    period_end = date(2026, 4, 30)
    return GeneratorConfig(
        profile="fixture",
        seed=seed,
        period_start=date(2026, 4, 1),
        period_end=period_end,
        reference_time=default_reference_time(period_end),
        chains=2,
        branches_min=3,
        branches_max=3,
        products_per_chain=40,
        ingredients=30,
        suppliers_per_chain=3,
    )


def demo_profile(seed: int = DEMO_SEED) -> GeneratorConfig:
    """Demo set (Q9): 3 chains, 10 to 30 branches, 2,000 products per chain, six months."""
    period_end = date(2026, 10, 31)
    return GeneratorConfig(
        profile="demo",
        seed=seed,
        period_start=date(2026, 5, 1),
        period_end=period_end,
        reference_time=default_reference_time(period_end),
        chains=3,
        branches_min=10,
        branches_max=30,
        products_per_chain=2000,
        ingredients=300,
        suppliers_per_chain=8,
    )


def scale_profile(
    *,
    seed: int,
    chains: int,
    branches_min: int,
    branches_max: int,
    products_per_chain: int,
    ingredients: int,
    suppliers_per_chain: int,
    period_start: date,
    period_end: date,
) -> GeneratorConfig:
    """NFR-08 scale profile (ADR-0010). Every size is explicit: no default size is invented here.

    The generator accepts it but never generates it by default; its figures are set in P8.
    """
    return GeneratorConfig(
        profile="scale",
        seed=seed,
        period_start=period_start,
        period_end=period_end,
        reference_time=default_reference_time(period_end),
        chains=chains,
        branches_min=branches_min,
        branches_max=branches_max,
        products_per_chain=products_per_chain,
        ingredients=ingredients,
        suppliers_per_chain=suppliers_per_chain,
    )


PROFILES = {"fixture": fixture_profile, "demo": demo_profile}

__all__ = [
    "ConfigError",
    "GeneratorConfig",
    "PROFILES",
    "SCHEMA_VERSION",
    "TIERS",
    "TIMEZONE",
    "business_day_end_utc",
    "canonical_config",
    "config_digest",
    "day_start_utc",
    "default_reference_time",
    "demo_profile",
    "fixture_profile",
    "scale_profile",
    "validate",
]
