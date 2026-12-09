"""Configuration of the P3 inventory read API (ADR-0013). Environment parsing only: no file is read.

The API is enabled only when ``INVENTORY_DATA_DIR`` is set (ADR-0013 owner decision). When it is
enabled, a configuration problem stops start-up with ``ImproperlyConfigured``; there is never a
fallback to another dataset, profile or time. The dataset itself is validated later, in
``AppConfig.ready()`` (``apps.inventory.runtime``).

The two fixture times are fixed constants of the fixture profile (decision G2). They are not
calculated here and no generator rule is copied; a test compares them with the generator's output.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

SUPPORTED_PROFILE = "fixture"

# The fixture profile (seed 20260401, period 2026-04-01 to 2026-04-30), measured on 2026-11-21:
# the generator's ``reference_time`` and the end of the business day of ``period_end``.
FIXTURE_REFERENCE_TIME_DEFAULT = "2026-05-05T21:00:00Z"
DEMO_EVALUATION_TIME_DEFAULT = "2026-04-30T21:00:00Z"

MODES = ("system", "demo")
DATASETS = ("clean", "defective")
DEFAULT_MAX_AGE_HOURS = 24

# The environment variables read by ``load_inventory_config`` (settings passes them in).
ENV_NAMES = (
    "FRESHNESS_MODE",
    "FRESHNESS_MAX_AGE_HOURS",
    "FRESHNESS_DEMO_EVALUATION_TIME",
    "INVENTORY_DATA_DIR",
    "INVENTORY_DATASET",
    "INVENTORY_CHAIN_ID",
    "INVENTORY_FIXTURE_REFERENCE_TIME",
)


@dataclass(frozen=True, slots=True)
class InventoryConfig:
    """A validated configuration of the enabled inventory API."""

    data_dir: Path
    chain_id: str
    mode: str
    dataset: str
    max_age: timedelta
    reference_time: datetime | None  # the dataset's reference time: demo mode only
    demo_evaluation_time: datetime | None  # the demo evaluation time: demo mode only


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def _timestamp(name: str, value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ImproperlyConfigured(
            f"{name} must be an ISO 8601 timestamp with a timezone, "
            "for example 2026-04-30T21:00:00Z"
        ) from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ImproperlyConfigured(
            f"{name} must carry a timezone (for example a trailing Z): "
            "a timestamp without one is invalid"
        )
    return parsed.astimezone(UTC)


def _max_age(value: str | None) -> timedelta:
    raw = _clean(value)
    if raw is None:
        return timedelta(hours=DEFAULT_MAX_AGE_HOURS)
    if not (raw.isascii() and raw.isdigit()) or int(raw) < 1:
        raise ImproperlyConfigured(
            "FRESHNESS_MAX_AGE_HOURS must be a whole number of hours, at least 1"
        )
    return timedelta(hours=int(raw))


def load_inventory_config(env: Mapping[str, str | None], *, debug: bool) -> InventoryConfig | None:
    """Validate the environment. Returns ``None`` when the API is disabled.

    The API is disabled when ``INVENTORY_DATA_DIR`` is not set. Checked even then: the mode, the
    dataset and the two guards (the demo mode needs ``DEBUG``; the defective dataset needs the demo
    mode). Checked when it is enabled: the chain, the maximum age and, in demo mode only, the two
    fixed times. In normal mode the demo settings are not read at all, so they have no effect.
    """
    mode = _clean(env.get("FRESHNESS_MODE")) or "system"
    if mode not in MODES:
        raise ImproperlyConfigured(f"FRESHNESS_MODE must be one of {', '.join(MODES)}")
    if mode == "demo" and not debug:
        raise ImproperlyConfigured("FRESHNESS_MODE=demo is rejected when DEBUG is false")

    dataset = _clean(env.get("INVENTORY_DATASET")) or "clean"
    if dataset not in DATASETS:
        raise ImproperlyConfigured(f"INVENTORY_DATASET must be one of {', '.join(DATASETS)}")
    if dataset == "defective" and mode != "demo":
        raise ImproperlyConfigured(
            "INVENTORY_DATASET=defective is allowed only when FRESHNESS_MODE=demo"
        )

    data_dir = _clean(env.get("INVENTORY_DATA_DIR"))
    if data_dir is None:
        return None  # disabled: nothing else is read and no URL is mounted

    chain_id = _clean(env.get("INVENTORY_CHAIN_ID"))
    if chain_id is None:
        raise ImproperlyConfigured("INVENTORY_CHAIN_ID is required when INVENTORY_DATA_DIR is set")
    max_age = _max_age(env.get("FRESHNESS_MAX_AGE_HOURS"))

    reference_time = demo_evaluation_time = None
    if mode == "demo":
        reference_time = _timestamp(
            "INVENTORY_FIXTURE_REFERENCE_TIME",
            _clean(env.get("INVENTORY_FIXTURE_REFERENCE_TIME")) or FIXTURE_REFERENCE_TIME_DEFAULT,
        )
        demo_evaluation_time = _timestamp(
            "FRESHNESS_DEMO_EVALUATION_TIME",
            _clean(env.get("FRESHNESS_DEMO_EVALUATION_TIME")) or DEMO_EVALUATION_TIME_DEFAULT,
        )
    return InventoryConfig(
        data_dir=Path(data_dir),
        chain_id=chain_id,
        mode=mode,
        dataset=dataset,
        max_age=max_age,
        reference_time=reference_time,
        demo_evaluation_time=demo_evaluation_time,
    )
