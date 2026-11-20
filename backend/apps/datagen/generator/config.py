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
    return problems


def canonical_config(config: GeneratorConfig) -> dict[str, object]:
    """JSON-ready form of the configuration, with a fixed spelling of dates and times."""
    result: dict[str, object] = {}
    for name in config.__dataclass_fields__:
        value = getattr(config, name)
        if isinstance(value, datetime):
            value = value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        elif isinstance(value, date):
            value = value.isoformat()
        elif isinstance(value, tuple):
            value = list(value)
        result[name] = value
    return result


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
