"""Daily inventory and demand simulation of one assortment pair (ADR-0011, plan sections 3 and 5).

Stock equation: ``EndingStock = OpeningStock + Receipts + RestockedUnits - SoldUnits``. Demand is
``sold - returned``; only restockable returns increase stock. Observed sales never exceed the stock
that is available (partial sales are allowed); the part that could not be sold is lost demand and
goes to the ground truth, not to the ledger.

Event order within a business date: opening adjustment, receipts, replenishment review, sales
capped by stock, then returns (restockable returns are available from the next day). The
replenishment logic is the generator's own and deliberately imperfect: it never uses the system's
replenishment or coverage logic.

Everything is integer arithmetic on a per-pair random stream, so a pair does not depend on any
other pair or on the order in which pairs are processed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .config import GeneratorConfig
from .reporting import Calendar
from .rng import below, make_rng, randint, round_half_up_div

# Order of the event types inside one business date (also the order of rows in a ledger file).
TYPE_ORDER = {"adjustment": 0, "receipt": 1, "sale": 2, "return": 3}


@dataclass(frozen=True)
class LedgerEvent:
    """A daily aggregated ledger record of a pair, before reporting decides when it is recorded."""

    business_date: date
    type: str  # adjustment | receipt | sale | return
    quantity_delta: int  # the inventory effect (a return adds only its restocked units)
    returned_units: int | None = None  # return rows only
    restocked_units: int | None = None  # return rows only
    own_recorded_at: datetime | None = (
        None  # receipt and adjustment; sale and return use the report
    )


@dataclass(frozen=True)
class LostDemand:
    business_date: date
    lost_units: int


@dataclass(frozen=True)
class PairSimulation:
    events: tuple[LedgerEvent, ...]
    lost_demand: tuple[LostDemand, ...]
    final_stock: int  # truth: the stock at the end of the last business date
    demand_days: int  # days on which a demand occurred (a sale or lost demand)


def average_demand_x1000(config: GeneratorConfig, tier_number: int) -> int:
    """Expected units per day of a pair of the tier, times 1000 (probability x mean)."""
    return (
        config.sale_probability_permille[tier_number]
        * config.sale_units_mean_x10[tier_number]
        // 10
    )


def order_up_to_level(
    interval_days: int, lead_days: int, cover_days: int, average_x1000: int
) -> int:
    """Order-up-to level in units (owner decision, 2026-11-20).

    ``cover_days`` is extra cover on top of the review interval and the lead time, not the total
    cover: ``(interval + lead + cover_days) x average daily demand``, rounded half up, at least 1.
    """
    return max(1, round_half_up_div((interval_days + lead_days + cover_days) * average_x1000, 1000))


def _units(rng, config: GeneratorConfig, tier_number: int) -> int:
    """Units of one sale day: 1 plus a geometric tail whose mean is ``sale_units_mean_x10 / 10``."""
    keep_going = 1000 - 10000 // config.sale_units_mean_x10[tier_number]
    units = 1
    while units < config.max_units_per_sale_day and below(rng, 1000) < keep_going:
        units += 1
    return units


def simulate_pair(
    config: GeneratorConfig,
    calendar: Calendar,
    branch_id: str,
    product_id: str,
    tier_number: int,
    lead_time_days: int | None,
) -> PairSimulation:
    rng = make_rng(config.seed, "pair", branch_id, product_id)
    average = average_demand_x1000(config, tier_number)
    interval = randint(rng, *config.review_interval_days)
    first_review = randint(rng, 0, interval - 1)
    cover_days = randint(rng, *config.order_cover_days)
    opening_days = randint(rng, *config.opening_cover_days)
    lead = lead_time_days if lead_time_days is not None else randint(rng, *config.lead_time_days)
    target = order_up_to_level(interval, lead, cover_days, average)
    opening = max(1, round_half_up_div(opening_days * average, 1000))

    # Own recorded_at times come from a separate stream, so that changing ``own_record_minutes``
    # never changes the demand, the orders or the returns of the pair.
    time_rng = make_rng(config.seed, "own-record", branch_id, product_id)
    low, high = config.own_record_minutes

    def own_time(day: date) -> datetime:
        return calendar.end[day] + timedelta(minutes=randint(time_rng, low, high))

    events: list[LedgerEvent] = []
    lost: list[LostDemand] = []
    orders: dict[int, int] = {}  # arrival day index -> units
    returns: dict[int, list[int]] = {}  # day index -> [returned, restocked]
    stock = 0
    demand_days = 0

    for index, day in enumerate(calendar.days):
        if index == 0:
            stock = opening
            events.append(LedgerEvent(day, "adjustment", opening, own_recorded_at=own_time(day)))

        arriving = orders.pop(index, 0)
        if arriving:
            stock += arriving
            events.append(LedgerEvent(day, "receipt", arriving, own_recorded_at=own_time(day)))

        if index >= first_review and (index - first_review) % interval == 0:
            if below(rng, 1000) >= config.missed_order_permille:
                wanted = target - stock - sum(orders.values())
                if wanted > 0:
                    arrival = index + lead
                    orders[arrival] = orders.get(arrival, 0) + wanted

        if below(rng, 1000) < config.sale_probability_permille[tier_number]:
            demand_days += 1
            demand = _units(rng, config, tier_number)
            sold = min(demand, stock)
            if demand > sold:
                lost.append(LostDemand(day, demand - sold))
            if sold:
                stock -= sold
                events.append(LedgerEvent(day, "sale", -sold))
                if below(rng, 1000) < config.return_probability_permille:
                    returned = randint(rng, 1, sold)
                    restocked = sum(
                        1 for _ in range(returned) if below(rng, 1000) < config.restockable_permille
                    )
                    due = index + randint(rng, 0, config.return_max_lag_days)
                    if due < len(calendar.days):
                        pending = returns.setdefault(due, [0, 0])
                        pending[0] += returned
                        pending[1] += restocked

        due_today = returns.pop(index, None)
        if due_today:
            returned, restocked = due_today
            stock += restocked
            events.append(LedgerEvent(day, "return", restocked, returned, restocked))

    return PairSimulation(tuple(events), tuple(lost), stock, demand_days)
