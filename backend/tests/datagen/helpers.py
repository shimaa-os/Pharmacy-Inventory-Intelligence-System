"""Shared helpers of the batch B tests: read the files the generator wrote."""

import csv
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ORDER = {"adjustment": 0, "receipt": 1, "sale": 2, "return": 3}
CAIRO = ZoneInfo("Africa/Cairo")


def read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def parse(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


class Dataset:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.ledger = [
            row for f in sorted((root / "transactions").rglob("*.csv")) for row in read(f)
        ]
        self.reporting = read(root / "branch_reporting_days.csv")
        self.snapshots = read(root / "inventory_snapshots.csv")
        self.assortment = read(root / "assortment.csv")
        self.lost = read(root / "ground_truth" / "lost_demand.csv")
        self.withheld = read(root / "ground_truth" / "withheld_rows.csv")
        self.tier = {(a["branch_id"], a["product_id"]): a["tier"] for a in self.assortment}

    def by_pair(self) -> dict[tuple[str, str], list[dict[str, str]]]:
        pairs: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
        for row in self.ledger:
            pairs[(row["branch_id"], row["product_id"])].append(row)
        return pairs
