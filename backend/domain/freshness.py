"""Inventory data freshness: how trustworthy is a stock observation? (FR-05, FR-06, NFR-02)

Types only. Planned contract (P5)::

    assess_freshness(observation: StockObservation, now: datetime, policy: FreshnessPolicy)
        -> FreshnessAssessment

``now`` is always passed in explicitly (no clock inside the domain) so results are reproducible.

PROVISIONAL SHAPE (open question Q22). Q5 was accepted on 2026-11-19 (ADR-0007) as "24h fresh, >72h
stale", which leaves 24-72h undefined. Q22 asks which status applies in that gap and whether there
is one threshold or two. The types below do NOT answer that: a single ``max_age`` and the three
statuses ``fresh``/``stale``/``unknown`` are only a placeholder shape. If Q22 adds an intermediate
status or a second threshold, ``FreshnessStatus``, ``FreshnessPolicy`` and the tests that pin them
will change. ``FreshnessPolicy`` has no default for the same reason.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum


class FreshnessStatus(Enum):
    """Provisional: three values as in ``docs/DATABASE_DESIGN.md``; Q22 may add a fourth."""

    FRESH = "fresh"
    STALE = "stale"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class FreshnessPolicy:
    """How old an observation may be before it is no longer trusted. No default (Q5/Q22).

    Provisional: a single ``max_age`` presumes one threshold, which Q22 has not decided.
    """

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
