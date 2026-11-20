"""Tier-based assortment (A3, ADR-0011, plan section 4.8).

For each tier, a product is available in ``max(1, round_half_up(share x branches))`` branches of its
chain, chosen by seed, so every product is in at least one branch. The product list of a chain is
split into tiers by the largest-remainder method, with no minimum per tier. The assortment is
logical output (``chain_id``, ``branch_id``, ``product_id``, ``tier``) and is fixed for the period.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .catalog import Catalog
from .config import TIERS, GeneratorConfig
from .rng import largest_remainder, make_rng, round_half_up_div, sample_indices, shuffled


@dataclass(frozen=True)
class AssortmentRow:
    chain_id: str
    branch_id: str
    product_id: str
    tier: str


def branch_count(share_permille: int, n_branches: int) -> int:
    """Branches that carry a product of a tier: half-up rounding, at least 1, at most all."""
    return min(n_branches, max(1, round_half_up_div(share_permille * n_branches, 1000)))


def tier_counts(n_products: int, permilles: Sequence[int]) -> list[int]:
    """Number of products per tier (core, regular, tail), adding up to ``n_products``."""
    return largest_remainder(n_products, permilles)


def build_assortment(config: GeneratorConfig, catalog: Catalog) -> tuple[AssortmentRow, ...]:
    rows: list[tuple[int, int, int, AssortmentRow]] = []
    for chain in catalog.chains:
        c = chain.index
        branches = [b for b in catalog.branches if b.chain_index == c]
        products = [p for p in catalog.products if p.chain_index == c]
        counts = tier_counts(len(products), config.tier_product_permille)

        order = shuffled(make_rng(config.seed, "tiers", c), range(len(products)))
        tier_of: dict[int, int] = {}
        start = 0
        for tier_number, count in enumerate(counts):
            for product_position in order[start : start + count]:
                tier_of[product_position] = tier_number
            start += count

        for position, product in enumerate(products):
            tier_number = tier_of[position]
            k = branch_count(config.tier_branch_permille[tier_number], len(branches))
            chosen = sorted(
                sample_indices(
                    make_rng(config.seed, "assortment", c, product.index), len(branches), k
                )
            )
            for branch_position in chosen:
                branch = branches[branch_position]
                rows.append(
                    (
                        c,
                        branch.index,
                        product.index,
                        AssortmentRow(
                            chain.chain_id, branch.branch_id, product.product_id, TIERS[tier_number]
                        ),
                    )
                )
    rows.sort(key=lambda r: r[:3])  # chain, then branch, then product
    return tuple(row for _, _, _, row in rows)
