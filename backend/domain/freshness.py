"""Inventory data freshness: how trustworthy is a stock observation? (FR-05, FR-06, NFR-02)

Types only. Planned contract (P5)::

    assess_freshness(observation: StockObservation, now: datetime, policy: FreshnessPolicy)
        -> FreshnessAssessment

``now`` is always passed in explicitly (no clock inside the domain) so results are reproducible.
Open question Q22: the stale threshold is undecided, so ``FreshnessPolicy`` has no default.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum


class FreshnessStatus(Enum):
    FRESH = "fresh"
    STALE = "stale"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class FreshnessPolicy:
    """How old an observation may be before it is no longer trusted. No default (Q5/Q22)."""

    max_age: timedelta


@dataclass(frozen=True, slots=True)
class StockObservation:
    """A reported stock quantity and when it was reported.

    Data is carried as given: ``quantity`` may be negative and ``as_of`` may be missing
    (timezone-aware when present). Interpreting such values is the job of later functions.
    """

    quantity: int
    as_of: datetime | None


@dataclass(frozen=True, slots=True)
class FreshnessAssessment:
    status: FreshnessStatus
    age: timedelta | None
