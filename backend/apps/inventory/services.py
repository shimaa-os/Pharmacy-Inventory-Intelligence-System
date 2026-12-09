"""Joins the repository rows and the domain rule into the data the API returns (ADR-0013).

The service takes the evaluation time as an argument: it reads no clock and no setting, so its
results are reproducible. Business rules stay in the domain (``domain.freshness``).
"""

from dataclasses import dataclass
from datetime import datetime

from domain.freshness import (
    FreshnessPolicy,
    StockObservation,
    assess_freshness,
    is_timezone_aware,
)

from .runtime import InventoryRuntime


@dataclass(frozen=True, slots=True)
class SnapshotItem:
    """One stock snapshot as the API shows it."""

    product_id: str
    product_name: str
    quantity: int
    as_of: datetime | None  # only a valid, timezone-aware timestamp; otherwise None
    freshness: str
    issue: str | None


def snapshot_items(
    runtime: InventoryRuntime, branch_id: str, evaluation_time: datetime
) -> list[SnapshotItem]:
    """The snapshots of one branch of the configured chain, in product id order."""
    policy = FreshnessPolicy(max_age=runtime.config.max_age)
    items = []
    for row in runtime.dataset.snapshots_by_branch[branch_id]:
        observation = StockObservation(row.quantity, row.as_of, row.as_of_malformed)
        assessment = assess_freshness(observation, evaluation_time, policy)
        valid = row.as_of is not None and is_timezone_aware(row.as_of)
        items.append(
            SnapshotItem(
                product_id=row.product_id,
                product_name=runtime.dataset.product_names[row.product_id],
                quantity=row.quantity,
                as_of=row.as_of if valid else None,
                freshness=assessment.status.value,
                issue=assessment.issue.value if assessment.issue else None,
            )
        )
    return items
