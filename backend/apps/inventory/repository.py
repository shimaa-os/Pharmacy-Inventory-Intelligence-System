"""File repository adapter: the only code that reads the P2 CSV files (ADR-0013 decision 2).

CSV files -> this adapter -> services and domain -> DRF API. The rest of the code sees plain rows
and never learns that files exist, so a P4 database adapter can replace this module only.

The adapter reads the CSV output by path. It does not import the P2 generator (a static test checks
this). The whole chain is read once and held in memory, immutable; the dataset is small by design
(the demo profile has about 1,100 snapshots per branch).

Bad *data* never raises while a request is served: a missing or malformed ``as_of`` is reported to
the domain, which turns it into ``unknown`` with an issue. Problems with the *files* (a missing
file, a missing column, an unknown chain, a quantity that is not a number) raise ``DatasetError`` at
start-up, where ``AppConfig.ready()`` turns them into ``ImproperlyConfigured``.
"""

import csv
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


class DatasetError(Exception):
    """The files of the configured dataset cannot be used. The message is for the operator."""


@dataclass(frozen=True, slots=True)
class BranchRow:
    branch_id: str
    name: str


@dataclass(frozen=True, slots=True)
class ProductRow:
    product_id: str
    name: str
    dosage_form: str
    route: str


@dataclass(frozen=True, slots=True)
class SnapshotRow:
    branch_id: str
    product_id: str
    quantity: int
    as_of: datetime | None
    as_of_malformed: bool


@dataclass(frozen=True, slots=True)
class Dataset:
    """One chain of one dataset, sorted by id."""

    chain_id: str
    branches: tuple[BranchRow, ...]
    products: tuple[ProductRow, ...]
    snapshots_by_branch: dict[str, tuple[SnapshotRow, ...]]
    product_names: dict[str, str]

    def has_branch(self, branch_id: str) -> bool:
        return branch_id in self.snapshots_by_branch

    def search_products(self, text: str | None) -> tuple[ProductRow, ...]:
        """Products whose name contains ``text`` (case-insensitive); all of them for no text."""
        if not text:
            return self.products
        needle = text.casefold()
        return tuple(p for p in self.products if needle in p.name.casefold())


def parse_as_of(raw: str) -> tuple[datetime | None, bool]:
    """``(value, malformed)``: ``(None, False)`` for no value, ``(None, True)`` for a bad one.

    A timezone-naive value is returned as it is; the domain classifies it as invalid.
    """
    text = raw.strip()
    if not text:
        return None, False
    try:
        return datetime.fromisoformat(text), False
    except ValueError:
        return None, True


def read_manifest(data_dir: Path) -> dict:
    """The ``manifest.json`` of a P2 output directory. ``DatasetError`` when it cannot be used."""
    if not data_dir.is_dir():
        raise DatasetError(f"INVENTORY_DATA_DIR is not a directory: {data_dir}")
    path = data_dir / "manifest.json"
    if not path.is_file():
        raise DatasetError(
            "INVENTORY_DATA_DIR has no manifest.json (is it the output of "
            f"generate_synthetic_data?): {data_dir}"
        )
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        manifest = None
    if not isinstance(manifest, dict) or "profile" not in manifest:
        raise DatasetError(f"manifest.json is not a valid P2 manifest: {path}")
    return manifest


def _read(path: Path, required: tuple[str, ...]) -> list[dict[str, str]]:
    if not path.is_file():
        raise DatasetError(f"missing file: {path.name}")
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in required if c not in (reader.fieldnames or [])]
        if missing:
            raise DatasetError(f"{path.name} lacks the columns: {', '.join(missing)}")
        return list(reader)


def load_dataset(dataset_dir: Path, chain_id: str) -> Dataset:
    """Read the files of ``dataset_dir`` for one chain. ``DatasetError`` for unusable files."""
    chains = _read(dataset_dir / "chains.csv", ("chain_id", "name"))
    if chain_id not in {row["chain_id"] for row in chains}:
        raise DatasetError(f"chain {chain_id!r} is not in chains.csv")

    branches = tuple(
        sorted(
            (
                BranchRow(row["branch_id"], row["name"])
                for row in _read(dataset_dir / "branches.csv", ("branch_id", "chain_id", "name"))
                if row["chain_id"] == chain_id
            ),
            key=lambda branch: branch.branch_id,
        )
    )
    products = tuple(
        sorted(
            (
                ProductRow(row["product_id"], row["name"], row["dosage_form"], row["route"])
                for row in _read(
                    dataset_dir / "products.csv",
                    ("product_id", "chain_id", "name", "dosage_form", "route"),
                )
                if row["chain_id"] == chain_id
            ),
            key=lambda product: product.product_id,
        )
    )
    known_products = {p.product_id for p in products}
    by_branch: dict[str, list[SnapshotRow]] = {b.branch_id: [] for b in branches}

    columns = ("chain_id", "branch_id", "product_id", "quantity", "as_of")
    for row in _read(dataset_dir / "inventory_snapshots.csv", columns):
        if row["chain_id"] != chain_id:
            continue
        if row["branch_id"] not in by_branch:
            raise DatasetError(f"a snapshot names the unknown branch {row['branch_id']!r}")
        if row["product_id"] not in known_products:
            raise DatasetError(f"a snapshot names the unknown product {row['product_id']!r}")
        try:
            quantity = int(row["quantity"])
        except ValueError:
            raise DatasetError(
                f"a snapshot of {row['branch_id']}/{row['product_id']} has a quantity "
                "that is not a number"
            ) from None
        as_of, malformed = parse_as_of(row["as_of"])
        by_branch[row["branch_id"]].append(
            SnapshotRow(row["branch_id"], row["product_id"], quantity, as_of, malformed)
        )

    snapshots_by_branch = {
        branch_id: tuple(sorted(rows, key=lambda snapshot: snapshot.product_id))
        for branch_id, rows in by_branch.items()
    }
    names = {product.product_id: product.name for product in products}
    return Dataset(chain_id, branches, products, snapshots_by_branch, names)
