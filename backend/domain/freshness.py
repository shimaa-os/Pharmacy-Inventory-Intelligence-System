"""Inventory data freshness: how trustworthy is a stock observation? (FR-05, FR-06, NFR-02)

``assess_freshness(observation, now, policy)`` implements the rule decided in ADR-0013 (Q22):

* ``as_of`` missing                         -> ``unknown`` with the issue ``missing_as_of``;
* ``as_of`` timezone-naive or malformed     -> ``unknown`` with the issue ``invalid_as_of``;
* ``as_of`` later than ``now``              -> ``unknown`` with the issue ``future_as_of``
  (zero tolerance: a future timestamp is never ``fresh``);
* ``0 <= age <= policy.max_age``            -> ``fresh`` (exactly ``max_age`` is fresh);
* ``age > policy.max_age``                  -> ``stale``.

There is one threshold and no fourth state. The 72-hour threshold of Q5 is not part of this
classification. Every ``unknown`` result carries an issue; ``fresh`` and ``stale`` results carry
none.

``now`` is always passed in explicitly (no clock inside the domain) so results are reproducible, and
the policy is passed in because the domain holds no business-rule values (ADR-0005).
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum


class FreshnessStatus(Enum):
    """The three freshness states of the API contract (ADR-0013): no ``aging`` state."""

    FRESH = "fresh"
    STALE = "stale"
    UNKNOWN = "unknown"


class FreshnessIssue(Enum):
    """Why an observation is ``unknown``. The values are part of the API contract (ADR-0013 H5)."""

    MISSING_AS_OF = "missing_as_of"
    INVALID_AS_OF = "invalid_as_of"
    FUTURE_AS_OF = "future_as_of"


@dataclass(frozen=True, slots=True)
class FreshnessPolicy:
    """How old an observation may be before it is no longer fresh. No default value (ADR-0005).

    The caller passes the value (in P3: one global setting, ADR-0013 clarification B).
    """

    max_age: timedelta


@dataclass(frozen=True, slots=True)
class StockObservation:
    """A reported stock quantity and when it was reported.

    Data is carried as given: ``quantity`` may be negative and ``as_of`` may be missing or
    timezone-naive. ``as_of_malformed`` is set by the caller when the source held an ``as_of`` value
    that could not be read as a timestamp (``as_of`` is then ``None``).
    """

    quantity: int
    as_of: datetime | None
    as_of_malformed: bool = False


@dataclass(frozen=True, slots=True)
class FreshnessAssessment:
    """The result: a status, the age when it is known, and the issue behind ``unknown``."""

    status: FreshnessStatus
    age: timedelta | None
    issue: FreshnessIssue | None = None


def is_timezone_aware(value: datetime) -> bool:
    """True when ``value`` carries a usable UTC offset, not merely a ``tzinfo`` object.

    One definition for the whole codebase: the domain classifies ``unknown``/``invalid_as_of`` with
    it, and the service uses the same helper to decide whether the response may show ``as_of``, so
    the API can never call a timestamp valid that the domain calls invalid.
    """
    return value.tzinfo is not None and value.utcoffset() is not None


def assess_freshness(
    observation: StockObservation, now: datetime, policy: FreshnessPolicy
) -> FreshnessAssessment:
    """Classify one observation as of ``now``. ``now`` must be timezone-aware."""
    if not is_timezone_aware(now):
        raise ValueError("now must be timezone-aware")
    if observation.as_of_malformed:
        return _unknown(FreshnessIssue.INVALID_AS_OF)
    as_of = observation.as_of
    if as_of is None:
        return _unknown(FreshnessIssue.MISSING_AS_OF)
    if not is_timezone_aware(as_of):
        return _unknown(FreshnessIssue.INVALID_AS_OF)
    if as_of > now:
        return _unknown(FreshnessIssue.FUTURE_AS_OF)
    age = now - as_of
    status = FreshnessStatus.FRESH if age <= policy.max_age else FreshnessStatus.STALE
    return FreshnessAssessment(status=status, age=age)


def _unknown(issue: FreshnessIssue) -> FreshnessAssessment:
    return FreshnessAssessment(status=FreshnessStatus.UNKNOWN, age=None, issue=issue)
