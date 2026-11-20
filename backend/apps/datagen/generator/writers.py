"""CSV and manifest writers (plan sections 4.3 and 4.4).

Files are UTF-8 with ``\\n`` line endings and a fixed column order on every platform. The manifest
holds only deterministic data: schema version, profile, seed, a digest of the configuration, the
period and, per file, a relative path with ``/`` separators, the row count and the SHA-256.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Iterable, Sequence
from decimal import Decimal
from pathlib import Path

from .assortment import build_assortment
from .catalog import build_catalog
from .config import SCHEMA_VERSION, GeneratorConfig, config_digest


def _cell(value: object) -> str:
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def write_csv(path: Path, columns: Sequence[str], rows: Iterable[Sequence[object]]) -> int:
    """Write a CSV file and return the number of data rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow([_cell(value) for value in row])
            count += 1
    return count


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate_reference(config: GeneratorConfig, out_dir: Path) -> dict[str, object]:
    """Write the reference data files (batch A) and ``manifest.json``; return the manifest."""
    catalog = build_catalog(config)
    assortment = build_assortment(config, catalog)

    tables: dict[str, tuple[Sequence[str], list[Sequence[object]]]] = {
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

    files = []
    for name in sorted(tables):
        columns, rows = tables[name]
        count = write_csv(out_dir / name, columns, rows)
        files.append({"path": name, "rows": count, "sha256": _sha256(out_dir / name)})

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
