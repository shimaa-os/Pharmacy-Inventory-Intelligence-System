from collections import Counter
from dataclasses import replace

import pytest

from apps.datagen.generator.assortment import branch_count, build_assortment, tier_counts
from apps.datagen.generator.catalog import build_catalog
from apps.datagen.generator.config import demo_profile, fixture_profile

CORE, REGULAR, TAIL = 1000, 600, 200


@pytest.fixture(scope="module")
def config():
    return fixture_profile()


@pytest.fixture(scope="module")
def catalog(config):
    return build_catalog(config)


@pytest.fixture(scope="module")
def assortment(config, catalog):
    return build_assortment(config, catalog)


def test_branch_count_uses_half_up_rounding_with_a_minimum_of_one():
    # Fixture, 3 branches: 3, 1.8 -> 2, 0.6 -> 1 (plan section 4.8).
    assert [branch_count(s, 3) for s in (CORE, REGULAR, TAIL)] == [3, 2, 1]
    assert branch_count(TAIL, 1) == 1  # 0.2 rounds to 0, but the minimum is 1
    assert branch_count(TAIL, 2) == 1  # 0.4 -> 0 -> minimum 1
    assert branch_count(TAIL, 3) == 1
    assert branch_count(500, 5) == 3  # 2.5 rounds up, not to the even 2
    assert branch_count(CORE, 7) == 7  # never more than the branches


def test_tier_counts_add_up_to_the_product_count():
    assert tier_counts(40, (200, 500, 300)) == [8, 20, 12]
    assert tier_counts(2000, (200, 500, 300)) == [400, 1000, 600]
    assert tier_counts(3, (200, 500, 300)) == [1, 1, 1]
    assert tier_counts(1, (200, 500, 300)) == [0, 1, 0]  # no minimum per tier
    for n in range(1, 80):
        assert sum(tier_counts(n, (200, 500, 300))) == n


def test_fixture_has_152_pairs_76_per_chain_with_the_documented_tiers(assortment):
    assert len(assortment) == 152
    assert Counter(row.chain_id for row in assortment) == {"chain-01": 76, "chain-02": 76}
    assert Counter(row.tier for row in assortment) == {"core": 48, "regular": 80, "tail": 24}
    per_product = Counter(row.product_id for row in assortment)
    tier_of = {row.product_id: row.tier for row in assortment}
    expected = {"core": 3, "regular": 2, "tail": 1}
    assert all(count == expected[tier_of[pid]] for pid, count in per_product.items())
    tiers_per_chain = Counter((r.chain_id, r.tier) for r in assortment)
    assert tiers_per_chain[("chain-01", "core")] == 24  # 8 products x 3 branches
    assert tiers_per_chain[("chain-01", "regular")] == 40  # 20 x 2
    assert tiers_per_chain[("chain-01", "tail")] == 12  # 12 x 1


def test_every_product_is_in_at_least_one_branch_of_its_own_chain(catalog, assortment):
    branch_chain = {b.branch_id: b.chain_id for b in catalog.branches}
    product_chain = {p.product_id: p.chain_id for p in catalog.products}
    carried = {row.product_id for row in assortment}
    assert carried == set(product_chain)
    for row in assortment:
        assert branch_chain[row.branch_id] == row.chain_id == product_chain[row.product_id]
    assert len({(r.branch_id, r.product_id) for r in assortment}) == len(assortment)


def test_assortment_is_deterministic_and_ordered(config, catalog, assortment):
    assert build_assortment(config, catalog) == assortment
    keys = [(r.chain_id, r.branch_id, r.product_id) for r in assortment]
    assert keys == sorted(keys)
    other = build_assortment(
        replace(config, seed=config.seed + 1), build_catalog(replace(config, seed=config.seed + 1))
    )
    assert other != assortment


def test_a_product_keeps_its_tier_in_every_branch(assortment):
    tiers: dict[str, set[str]] = {}
    for row in assortment:
        tiers.setdefault(row.product_id, set()).add(row.tier)
    assert all(len(t) == 1 for t in tiers.values())


@pytest.mark.parametrize(("branches", "pairs"), [(10, 11_200), (20, 22_400), (30, 33_600)])
def test_demo_pairs_per_chain_match_the_plan_figures(branches, pairs):
    """Plan section 4.8: 400 core, 1,000 regular and 600 tail products per chain of 2,000."""
    demo = demo_profile()
    core, regular, tail = tier_counts(demo.products_per_chain, demo.tier_product_permille)
    total = (
        core * branch_count(CORE, branches)
        + regular * branch_count(REGULAR, branches)
        + tail * branch_count(TAIL, branches)
    )
    assert total == pairs


def test_a_demo_sized_assortment_builds_with_the_planned_shape():
    demo = replace(demo_profile(), chains=1, branches_min=10, branches_max=10)
    catalog = build_catalog(demo)
    assortment = build_assortment(demo, catalog)
    assert len(catalog.branches) == 10 and len(catalog.products) == 2000
    assert len(assortment) == 11_200
    assert len({row.product_id for row in assortment}) == 2000
