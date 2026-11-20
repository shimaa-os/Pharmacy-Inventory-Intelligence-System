import re
from collections import Counter
from dataclasses import replace
from decimal import Decimal

import pytest

from apps.datagen.generator.catalog import build_catalog, syllable_name
from apps.datagen.generator.config import fixture_profile
from apps.datagen.generator.units import (
    DOSAGE_FORMS,
    NAME_SPACE,
    STRENGTH_UNITS,
    normalize_strength,
)

ROUTES = {form: routes for form, routes, _ in DOSAGE_FORMS}


@pytest.fixture(scope="module")
def config():
    return fixture_profile()


@pytest.fixture(scope="module")
def catalog(config):
    return build_catalog(config)


def test_catalog_sizes_follow_the_profile(config, catalog):
    assert len(catalog.chains) == 2
    assert len(catalog.branches) == 6
    assert len(catalog.ingredients) == 30
    assert len(catalog.products) == 80
    assert len(catalog.suppliers) == 6
    assert len(catalog.product_suppliers) == 80  # one supplier per product


def test_same_seed_gives_the_same_catalog_and_other_seeds_differ(config, catalog):
    assert build_catalog(config) == catalog
    other = build_catalog(replace(config, seed=config.seed + 1))
    assert [p.name for p in other.products] != [p.name for p in catalog.products]


def test_a_chain_does_not_depend_on_how_many_chains_follow_it(config, catalog):
    three = build_catalog(replace(config, chains=3))
    first_two = [p for p in three.products if p.chain_index <= 2]
    assert first_two == list(catalog.products)


def test_every_name_is_synthetic_and_unique_where_it_must_be(catalog):
    for chain in catalog.chains:
        assert re.fullmatch(r"Synthetic Chain \d\d", chain.name)
    for branch in catalog.branches:
        assert re.fullmatch(r"Synthetic Branch \d\d-\d\d", branch.name)
    for supplier in catalog.suppliers:
        assert re.fullmatch(r"Synthetic Supplier \d\d-\d\d", supplier.name)
    ingredient_names = [i.name for i in catalog.ingredients]
    assert len(set(ingredient_names)) == len(ingredient_names)
    for chain in catalog.chains:
        names = [p.name for p in catalog.products if p.chain_index == chain.index]
        assert len(set(names)) == len(names)
    for name in ingredient_names + [p.name for p in catalog.products]:
        assert re.fullmatch(r"[A-Z][a-z]+", name)
        assert len(name) == 6  # three two-letter syllables


def test_syllable_names_are_distinct_and_use_only_the_syllable_table():
    names = {syllable_name(n) for n in range(0, NAME_SPACE, 997)}
    assert len(names) == len(range(0, NAME_SPACE, 997))
    assert syllable_name(0) == "Bababa"


def test_keys_are_stable_strings_and_foreign_keys_resolve(catalog):
    chain_ids = {c.chain_id for c in catalog.chains}
    assert chain_ids == {"chain-01", "chain-02"}
    assert {b.branch_id for b in catalog.branches} >= {"branch-01-01", "branch-02-03"}
    ingredient_ids = {i.ingredient_id for i in catalog.ingredients}
    product_ids = {p.product_id for p in catalog.products}
    supplier_ids = {s.supplier_id for s in catalog.suppliers}
    assert len(product_ids) == len(catalog.products)
    for branch in catalog.branches:
        assert branch.chain_id in chain_ids
    for product in catalog.products:
        assert product.chain_id in chain_ids
        assert product.ingredients
        for part in product.ingredients:
            assert part.ingredient_id in ingredient_ids
    for link in catalog.product_suppliers:
        assert link.product_id in product_ids and link.supplier_id in supplier_ids
        assert 2 <= link.lead_time_days <= 10
    suppliers_chain = {s.supplier_id: s.chain_id for s in catalog.suppliers}
    products_chain = {p.product_id: p.chain_id for p in catalog.products}
    for link in catalog.product_suppliers:  # a product uses a supplier of its own chain
        assert suppliers_chain[link.supplier_id] == products_chain[link.product_id]


def test_dosage_form_and_route_come_from_the_controlled_lists(catalog):
    for product in catalog.products:
        assert product.dosage_form in ROUTES
        assert product.route in ROUTES[product.dosage_form]


def test_ingredient_sets_are_sorted_distinct_and_some_products_are_compound(catalog):
    sizes = Counter(len(p.ingredients) for p in catalog.products)
    assert set(sizes) <= {1, 2, 3}
    assert sizes[1] > sizes[2] + sizes[3]
    for product in catalog.products:
        ids = [part.ingredient_id for part in product.ingredients]
        assert ids == sorted(set(ids))


def test_about_ten_percent_of_products_are_compound_in_a_larger_catalog(config):
    big = build_catalog(replace(config, products_per_chain=2000, chains=1))
    share = sum(1 for p in big.products if len(p.ingredients) > 1) / len(big.products)
    assert 0.05 < share < 0.15


def test_structured_groups_give_products_the_same_normalized_profile(catalog):
    """Products of one group share ingredient set, strength, form and route (Q6 matching)."""

    def profile(product):
        return (
            product.dosage_form,
            product.route,
            tuple(
                (part.ingredient_id, normalize_strength(part.strength_value, part.strength_unit))
                for part in product.ingredients
            ),
        )

    groups: dict[tuple[int, int], set] = {}
    for product in catalog.products:
        groups.setdefault((product.chain_index, product.group_index), set()).add(profile(product))
    assert all(len(profiles) == 1 for profiles in groups.values())
    sizes = Counter(
        sum(1 for p in catalog.products if (p.chain_index, p.group_index) == key) for key in groups
    )
    assert max(sizes) <= 4 and max(sizes) >= 2  # some products have alternatives to find


def test_strength_units_are_controlled_and_equivalent_spellings_normalize_equal(config):
    spelled = build_catalog(replace(config, products_per_chain=2000, chains=1))
    units = {part.strength_unit for p in spelled.products for part in p.ingredients}
    assert units <= set(STRENGTH_UNITS)
    assert "g" in units and "mg" in units  # the alternative spelling is used
    assert normalize_strength(Decimal("500"), "mg") == normalize_strength(Decimal("0.5"), "g")
    assert normalize_strength(Decimal("1000"), "mcg") == normalize_strength(Decimal("1"), "mg")
    assert normalize_strength(Decimal("5"), "ml") == (Decimal("5"), "ml")
    assert normalize_strength(Decimal("500"), "mg") != normalize_strength(Decimal("500"), "g")
    with pytest.raises(ValueError):
        normalize_strength(Decimal("1"), "oz")


def test_no_alternative_spelling_when_it_is_switched_off(config):
    plain = build_catalog(replace(config, alt_unit_spelling_permille=0, products_per_chain=400))
    mg_values = [
        part.strength_value
        for p in plain.products
        for part in p.ingredients
        if part.strength_unit == "mg"
    ]
    assert all(value == value.to_integral_value() for value in mg_values)
    assert all(
        part.strength_unit != "g" or part.strength_value in (1, 2)
        for p in plain.products
        for part in p.ingredients
    )


def test_a_product_name_never_equals_an_ingredient_name(config):
    """Also in a demo-sized catalog, where independent draws would collide (review M3)."""
    for size_config in (
        config,
        replace(config, chains=3, products_per_chain=2000, ingredients=300),
    ):
        catalog = build_catalog(size_config)
        ingredient_names = {i.name for i in catalog.ingredients}
        assert not ingredient_names & {p.name for p in catalog.products}
