"""Helpers of the inventory tests: a tiny hand-written dataset and a runtime builder."""

import csv
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from apps.inventory.config import DEMO_EVALUATION_TIME_DEFAULT, InventoryConfig
from apps.inventory.runtime import InventoryRuntime, build_runtime

DEMO_TIME = datetime.fromisoformat(DEMO_EVALUATION_TIME_DEFAULT)
SNAPSHOT_COLUMNS = [
    "chain_id",
    "branch_id",
    "product_id",
    "quantity",
    "as_of",
    "received_at",
    "source",
]


def write_csv(path: Path, columns: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _product(product_id: str, chain: str, name: str, form: str, route: str) -> dict[str, str]:
    return {
        "product_id": product_id,
        "chain_id": chain,
        "name": name,
        "dosage_form": form,
        "route": route,
    }


def write_dataset(
    root: Path,
    snapshots: list[dict[str, object]],
    *,
    profile: str = "fixture",
    seed: int = 1,
    subdir: str | None = None,
    products: list[dict[str, str]] | None = None,
) -> Path:
    """Write a small P2-shaped dataset: chains ``c1`` and ``c2``.

    ``c1`` owns the branches ``b1``, ``b2``, ``b4`` and the products ``p1``, ``p2``, ``p3``; ``c2``
    owns ``b3`` and ``p9``. The rows are written unsorted on purpose. ``snapshots`` are the rows of
    ``inventory_snapshots.csv``; ``products`` replaces the default products of ``c1`` when given.
    """
    root.mkdir(parents=True, exist_ok=True)
    (root / "manifest.json").write_text(
        json.dumps({"profile": profile, "seed": seed, "schema_version": 1}), encoding="utf-8"
    )
    base = root / subdir if subdir else root
    write_csv(
        base / "chains.csv",
        ["chain_id", "name"],
        [{"chain_id": "c1", "name": "Chain One"}, {"chain_id": "c2", "name": "Chain Two"}],
    )
    write_csv(
        base / "branches.csv",
        ["branch_id", "chain_id", "name"],
        [
            {"branch_id": "b4", "chain_id": "c1", "name": "Branch Four"},
            {"branch_id": "b2", "chain_id": "c1", "name": "Branch Two"},
            {"branch_id": "b1", "chain_id": "c1", "name": "Branch One"},
            {"branch_id": "b3", "chain_id": "c2", "name": "Branch Three"},
        ],
    )
    default_products = [
        _product("p3", "c1", "Zeta Tablet", "tablet", "oral"),
        _product("p1", "c1", "Alpha Syrup", "syrup", "oral"),
        _product("p2", "c1", "Beta Cream", "cream", "topical"),
    ]
    write_csv(
        base / "products.csv",
        ["product_id", "chain_id", "name", "dosage_form", "route"],
        (products if products is not None else default_products)
        + [_product("p9", "c2", "Other Chain Item", "tablet", "oral")],
    )
    write_csv(base / "inventory_snapshots.csv", SNAPSHOT_COLUMNS, snapshots)
    return root


def snapshot(
    branch: str, product: str, as_of: str, quantity: int = 5, chain: str = "c1"
) -> dict[str, object]:
    return {
        "chain_id": chain,
        "branch_id": branch,
        "product_id": product,
        "quantity": quantity,
        "as_of": as_of,
        "received_at": as_of,
        "source": "test",
    }


def iso(delta: timedelta) -> str:
    """A UTC timestamp ``delta`` before the demo evaluation time, as the generator writes it."""
    return (DEMO_TIME - delta).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_config(
    root: Path,
    *,
    chain: str = "c1",
    dataset: str = "clean",
    mode: str = "demo",
    max_age_hours: int = 24,
) -> InventoryConfig:
    return InventoryConfig(
        data_dir=root,
        chain_id=chain,
        mode=mode,
        dataset=dataset,
        max_age=timedelta(hours=max_age_hours),
        reference_time=DEMO_TIME if mode == "demo" else None,
        demo_evaluation_time=DEMO_TIME if mode == "demo" else None,
    )


def make_runtime(root: Path, **kwargs) -> InventoryRuntime:
    return build_runtime(make_config(root, **kwargs))


def standard_snapshots() -> list[dict[str, object]]:
    """Every freshness case, spread over the branches of ``c1`` (and one row of ``c2``)."""
    hour = timedelta(hours=1)
    return [
        # b1: fresh, stale, missing
        snapshot("b1", "p1", iso(hour)),
        snapshot("b1", "p2", iso(30 * hour)),
        snapshot("b1", "p3", ""),
        # b2: naive, malformed, future
        snapshot("b2", "p1", "2026-04-30T20:00:00"),
        snapshot("b2", "p2", "not-a-date"),
        snapshot("b2", "p3", iso(-hour)),
        # b4: exactly 24 h (fresh), just over 24 h (stale)
        snapshot("b4", "p1", iso(24 * hour)),
        snapshot("b4", "p2", iso(24 * hour + timedelta(seconds=1))),
        # c2
        snapshot("b3", "p9", iso(hour), chain="c2"),
    ]
