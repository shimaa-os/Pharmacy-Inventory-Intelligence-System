"""Stock coverage: how many days will the stock last, and how risky is that? (FR-07..FR-10)

Types only. Planned contract (P5)::

    estimate_coverage(inputs: CoverageInput, policy: CoveragePolicy) -> CoverageResult

``CoverageResult`` carries the *computed* values of the provisional ``forecast_result`` table in
``docs/DATABASE_DESIGN.md``: method, avg_daily_consumption, days_of_cover, risk_level,
suggested_reorder_qty, confidence, stock_used, stock_freshness and explanation. It does NOT carry
``stock_as_of`` or ``parameters`` (which that table keeps for reproducibility), nor the identity and
audit columns (ids, computed_at). The input window (window_start/window_end) is carried by
``DemandHistory`` rather than by the result. Whether the domain result should also carry
``stock_as_of`` and ``parameters``, or the service layer adds them when it stores a result, is not
decided here.
Decided 2026-11-19 (ADR-0007): Q7 (risk thresholds 14/7/3 days, target 30, configurable;
``CoveragePolicy`` has no defaults) and Q23 (a day without a sales record is zero if the branch
reported that day, unknown if it did not). ``DemandHistory`` itself still makes no assumption
about missing days.
"""

from dataclasses import dataclass
from datetime import date
from enum import Enum

from domain.freshness import FreshnessAssessment, FreshnessStatus, StockObservation


class RiskLevel(Enum):
    OK = "ok"
    WATCH = "watch"
    AT_RISK = "at_risk"
    CRITICAL = "critical"
    UNKNOWN = "unknown"


class Confidence(Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass(frozen=True, slots=True)
class DailyDemand:
    day: date
    units: int


@dataclass(frozen=True, slots=True)
class DemandHistory:
    """Observed demand in ``[window_start, window_end]``; missing days are NOT interpreted (Q23)."""

    window_start: date
    window_end: date
    days: tuple[DailyDemand, ...]


@dataclass(frozen=True, slots=True)
class CoveragePolicy:
    """Risk thresholds in days of cover and the replenishment target. No defaults (Q7)."""

    watch_below_days: float
    at_risk_below_days: float
    critical_below_days: float
    target_cover_days: float


@dataclass(frozen=True, slots=True)
class CoverageInput:
    stock: StockObservation
    freshness: FreshnessAssessment
    demand: DemandHistory
    lead_time_days: int | None


@dataclass(frozen=True, slots=True)
class CoverageResult:
    method: str
    avg_daily_consumption: float | None
    days_of_cover: float | None
    risk_level: RiskLevel
    suggested_reorder_qty: int | None
    confidence: Confidence
    stock_used: int | None
    stock_freshness: FreshnessStatus
    explanation: tuple[str, ...]
