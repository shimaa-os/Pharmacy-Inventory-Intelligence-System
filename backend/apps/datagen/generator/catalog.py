"""Synthetic catalog: chains, branches, ingredients, products and suppliers (plan section 4.7).

Every name is synthetic: chains, branches and suppliers are numbered ("Synthetic Chain 01"), and
product and ingredient names are generated from syllables. They are not names of real drugs,
active substances or organizations. Products are per chain (Q4); ingredients are a global reference.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal
from random import Random

from .config import GeneratorConfig
from .rng import (
    below,
    make_rng,
    randint,
    sample_distinct,
    sample_indices,
    weighted_choice,
)
from .units import DOSAGE_FORMS, NAME_SPACE, NAME_SYLLABLES, STRENGTH_CHOICES, SYLLABLES


@dataclass(frozen=True)
class Chain:
    index: int  # 1-based
    chain_id: str
    name: str


@dataclass(frozen=True)
class Branch:
    chain_index: int
    index: int  # 1-based within the chain
    branch_id: str
    chain_id: str
    name: str


@dataclass(frozen=True)
class Ingredient:
    index: int  # 1-based
    ingredient_id: str
    name: str


@dataclass(frozen=True)
class ProductIngredient:
    ingredient_id: str
    strength_value: Decimal
    strength_unit: str


@dataclass(frozen=True)
class Product:
    chain_index: int
    index: int  # 1-based within the chain
    product_id: str
    chain_id: str
    name: str
    dosage_form: str
    route: str
    ingredients: tuple[ProductIngredient, ...]
    group_index: int  # generation detail, not written to the output


@dataclass(frozen=True)
class Supplier:
    chain_index: int
    index: int
    supplier_id: str
    chain_id: str
    name: str


@dataclass(frozen=True)
class ProductSupplier:
    product_id: str
    supplier_id: str
    lead_time_days: int


@dataclass(frozen=True)
class Catalog:
    chains: tuple[Chain, ...]
    branches: tuple[Branch, ...]
    ingredients: tuple[Ingredient, ...]
    products: tuple[Product, ...]
    suppliers: tuple[Supplier, ...]
    product_suppliers: tuple[ProductSupplier, ...]


def syllable_name(number: int) -> str:
    """Name for ``number`` in ``[0, NAME_SPACE)``: three syllables, capitalized."""
    parts = []
    for _ in range(NAME_SYLLABLES):
        number, digit = divmod(number, len(SYLLABLES))
        parts.append(SYLLABLES[digit])
    return "".join(reversed(parts)).capitalize()


def _name_numbers(
    seed: int, kind: str, count: int, *keys: object, exclude: Collection[int] = ()
) -> list[int]:
    return sample_distinct(make_rng(seed, kind, *keys), NAME_SPACE, count, exclude)


def _strength(rng: Random) -> tuple[Decimal, str]:
    unit = weighted_choice(
        rng, [u for u, _, _ in STRENGTH_CHOICES], [w for _, _, w in STRENGTH_CHOICES]
    )
    values = next(v for u, v, _ in STRENGTH_CHOICES if u == unit)
    return Decimal(values[below(rng, len(values))]), unit


def _respell(rng: Random, value: Decimal, unit: str, alt_permille: int) -> tuple[Decimal, str]:
    """Sometimes write a mg strength in g: the normalized strength does not change."""
    if unit == "mg" and below(rng, 1000) < alt_permille:
        return (value / 1000).normalize(), "g"
    return value, unit


def build_catalog(config: GeneratorConfig) -> Catalog:
    seed = config.seed

    chains = tuple(
        Chain(c, f"chain-{c:02d}", f"Synthetic Chain {c:02d}") for c in range(1, config.chains + 1)
    )

    ingredient_numbers = _name_numbers(seed, "ingredient-names", config.ingredients)
    ingredients = tuple(
        Ingredient(i, f"ing-{i:03d}", syllable_name(ingredient_numbers[i - 1]))
        for i in range(1, config.ingredients + 1)
    )

    branches: list[Branch] = []
    suppliers: list[Supplier] = []
    products: list[Product] = []
    product_suppliers: list[ProductSupplier] = []

    for chain in chains:
        c = chain.index
        n_branches = randint(
            make_rng(seed, "branch-count", c), config.branches_min, config.branches_max
        )
        for b in range(1, n_branches + 1):
            branches.append(
                Branch(
                    c,
                    b,
                    f"branch-{c:02d}-{b:02d}",
                    chain.chain_id,
                    f"Synthetic Branch {c:02d}-{b:02d}",
                )
            )
        chain_suppliers = [
            Supplier(
                c, s, f"sup-{c:02d}-{s:02d}", chain.chain_id, f"Synthetic Supplier {c:02d}-{s:02d}"
            )
            for s in range(1, config.suppliers_per_chain + 1)
        ]
        suppliers.extend(chain_suppliers)

        # A product name never equals an ingredient name, so readers and P6 are not confused.
        names = [
            syllable_name(n)
            for n in _name_numbers(
                seed, "product-names", config.products_per_chain, c, exclude=ingredient_numbers
            )
        ]
        rng = make_rng(seed, "groups", c)
        lead_rng = make_rng(seed, "lead-times", c)
        created = 0
        group_index = 0
        while created < config.products_per_chain:
            group_index += 1
            size = min(config.products_per_chain - created, randint(rng, 1, config.group_size_max))
            compound = below(rng, 1000) < config.compound_permille
            count = randint(rng, 2, 3) if compound else 1
            ingredient_idx = sorted(sample_indices(rng, config.ingredients, count))
            base_strengths = [_strength(rng) for _ in ingredient_idx]
            form, routes, _ = weighted_choice(
                rng, DOSAGE_FORMS, [weight for _, _, weight in DOSAGE_FORMS]
            )
            route = routes[below(rng, len(routes))]
            for _ in range(size):
                created += 1
                parts = []
                for i, (value, unit) in zip(ingredient_idx, base_strengths, strict=True):
                    value, unit = _respell(rng, value, unit, config.alt_unit_spelling_permille)
                    parts.append(ProductIngredient(ingredients[i].ingredient_id, value, unit))
                product_id = f"prod-{c:02d}-{created:04d}"
                products.append(
                    Product(
                        c,
                        created,
                        product_id,
                        chain.chain_id,
                        names[created - 1],
                        form,
                        route,
                        tuple(parts),
                        group_index,
                    )
                )
                supplier = chain_suppliers[below(lead_rng, len(chain_suppliers))]
                product_suppliers.append(
                    ProductSupplier(
                        product_id, supplier.supplier_id, randint(lead_rng, *config.lead_time_days)
                    )
                )

    return Catalog(
        chains,
        tuple(branches),
        ingredients,
        tuple(products),
        tuple(suppliers),
        tuple(product_suppliers),
    )
