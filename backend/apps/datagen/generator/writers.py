"""CSV and manifest writers (plan sections 4.3 and 4.4).

Files are UTF-8 with ``\\n`` line endings and a fixed column order on every platform. The manifest
holds only deterministic data: schema version, profile, seed, a digest of the configuration, the
period and, per file, a relative path with ``/`` separators, the row count and the SHA-256.

The ledger is written per branch (``transactions/<chain>/<branch>.csv``); only one branch is held in
memory at a time. The ground truth goes to ``ground_truth/`` and is never loaded into a database.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Iterable, Sequence
from contextlib import ExitStack
from decimal import Decimal
from pathlib import Path
from typing import TextIO

from .assortment import AssortmentRow, build_assortment
from .branch import (
    LEDGER_COLUMNS,
    LOST_DEMAND_COLUMNS,
    REPORTING_DAY_COLUMNS,
    SNAPSHOT_COLUMNS,
    WITHHELD_COLUMNS,
    build_branch,
)
from .catalog import Catalog, build_catalog
from .config import SCHEMA_VERSION, ConfigError, GeneratorConfig, config_digest
from .reporting import Calendar

DEFAULT_CHUNK_SIZE = 10_000


def _cell(value: object) -> str:
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


class CsvSink:
    """A CSV file written in chunks; the content does not depend on the chunk size."""

    def __init__(
        self, stack: ExitStack, path: Path, columns: Sequence[str], chunk_size: int
    ) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.rows = 0
        self._chunk_size = max(1, chunk_size)
        self._buffer: list[list[str]] = []
        self._handle: TextIO = stack.enter_context(path.open("w", encoding="utf-8", newline=""))
        self._writer = csv.writer(self._handle, lineterminator="\n")
        self._writer.writerow(columns)
        stack.callback(self.flush)

    def write(self, rows: Iterable[Sequence[object]]) -> None:
        for row in rows:
            self._buffer.append([_cell(value) for value in row])
            self.rows += 1
            if len(self._buffer) >= self._chunk_size:
                self.flush()

    def flush(self) -> None:
        if self._buffer:
            self._writer.writerows(self._buffer)
            self._buffer.clear()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _reference_tables(
    catalog: Catalog, assortment: Sequence[AssortmentRow]
) -> dict[str, tuple[Sequence[str], list[Sequence[object]]]]:
    return {
        "chains.csv": (("chain_id", "name"), [(c.chain_id, c.name) for c in catalog.chains]),
        "branches.csv": (
            ("branch_id", "chain_id", "name"),
            [(b.branch_id, b.chain_id, b.name) for b in catalog.branches],
        ),
        "ingredients.csv": (
            ("ingredient_id", "name"),
            [(i.ingredient_id, i.name) for i in catalog.ingredients],
        ),
        "products.csv": (
            ("product_id", "chain_id", "name", "dosage_form", "route"),
            [(p.product_id, p.chain_id, p.name, p.dosage_form, p.route) for p in catalog.products],
        ),
        "product_ingredients.csv": (
            ("product_id", "ingredient_id", "strength_value", "strength_unit"),
            [
                (p.product_id, i.ingredient_id, i.strength_value, i.strength_unit)
                for p in catalog.products
                for i in p.ingredients
            ],
        ),
        "suppliers.csv": (
            ("supplier_id", "chain_id", "name"),
            [(s.supplier_id, s.chain_id, s.name) for s in catalog.suppliers],
        ),
        "product_suppliers.csv": (
            ("product_id", "supplier_id", "lead_time_days"),
            [
                (ps.product_id, ps.supplier_id, ps.lead_time_days)
                for ps in catalog.product_suppliers
            ],
        ),
        "assortment.csv": (
            ("chain_id", "branch_id", "product_id", "tier"),
            [(a.chain_id, a.branch_id, a.product_id, a.tier) for a in assortment],
        ),
    }


def generate(
    config: GeneratorConfig, out_dir: Path, chunk_size: int = DEFAULT_CHUNK_SIZE
) -> dict[str, object]:
    """Write every file of the clean dataset and ``manifest.json``; return the manifest."""
    catalog = build_catalog(config)
    assortment = build_assortment(config, catalog)
    calendar = Calendar.build(config)

    branch_ids = {b.branch_id for b in catalog.branches}
    unknown = sorted({b for b, _ in config.silent_branches} - branch_ids)
    if unknown:
        raise ConfigError(f"silent_branches names branches that do not exist: {unknown}")
    last_reported = dict(config.silent_branches)

    pairs_of: dict[str, list[AssortmentRow]] = {}
    for row in assortment:
        pairs_of.setdefault(row.branch_id, []).append(row)
    product_index = {p.product_id: p.index for p in catalog.products}
    lead_times = {ps.product_id: ps.lead_time_days for ps in catalog.product_suppliers}

    written: list[CsvSink] = []
    with ExitStack() as stack:

        def sink(relative: str, columns: Sequence[str]) -> CsvSink:
            result = CsvSink(stack, out_dir / relative, columns, chunk_size)
            written.append(result)
            return result

        for name, (columns, rows) in sorted(_reference_tables(catalog, assortment).items()):
            sink(name, columns).write(rows)

        reporting_days = sink("branch_reporting_days.csv", REPORTING_DAY_COLUMNS)
        snapshots = sink("inventory_snapshots.csv", SNAPSHOT_COLUMNS)
        lost_demand = sink("ground_truth/lost_demand.csv", LOST_DEMAND_COLUMNS)
        withheld = sink("ground_truth/withheld_rows.csv", WITHHELD_COLUMNS)

        for branch in catalog.branches:
            output = build_branch(
                config,
                calendar,
                branch,
                pairs_of.get(branch.branch_id, []),
                product_index,
                lead_times,
                last_reported.get(branch.branch_id),
            )
            with ExitStack() as branch_stack:  # one ledger file open at a time
                ledger = CsvSink(
                    branch_stack,
                    out_dir / "transactions" / branch.chain_id / f"{branch.branch_id}.csv",
                    LEDGER_COLUMNS,
                    chunk_size,
                )
                ledger.write(output.ledger)
            written.append(ledger)
            reporting_days.write(output.reporting_days)
            snapshots.write(output.snapshots)
            lost_demand.write(output.lost_demand)
            withheld.write(output.withheld)

    files = [
        {
            "path": item.path.relative_to(out_dir).as_posix(),
            "rows": item.rows,
            "sha256": _sha256(item.path),
        }
        for item in written
    ]
    files.sort(key=lambda entry: entry["path"])

    manifest: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "profile": config.profile,
        "seed": config.seed,
        "config_digest": config_digest(config),
        "period": {"start": config.period_start.isoformat(), "end": config.period_end.isoformat()},
        "files": files,
    }
    text = json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    with (out_dir / "manifest.json").open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return manifest
