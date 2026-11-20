import random

import pytest

from apps.datagen.generator import rng


def test_derive_seed_is_stable_and_uses_sha256():
    # Fixed values: they must be the same on every platform and Python version.
    assert rng.derive_seed(1, "x", 2) == 4179644694537424038
    assert rng.make_rng(1, "x").getrandbits(32) == 2003366970
    assert rng.derive_seed(1, "x", 2) != rng.derive_seed(1, "x", 3)
    assert rng.derive_seed(1, "x", 2) != rng.derive_seed(2, "x", 2)
    assert rng.derive_seed(1, "ab", 3) != rng.derive_seed(1, "a", "b3")


def test_same_inputs_give_the_same_sequence():
    a = rng.make_rng(7, "kind", 1)
    b = rng.make_rng(7, "kind", 1)
    assert [rng.randint(a, 0, 99) for _ in range(50)] == [rng.randint(b, 0, 99) for _ in range(50)]


def test_below_and_randint_cover_the_range_and_respect_bounds():
    r = rng.make_rng(1, "t")
    assert {rng.below(r, 5) for _ in range(500)} == {0, 1, 2, 3, 4}
    assert {rng.randint(r, 2, 4) for _ in range(300)} == {2, 3, 4}
    assert rng.below(r, 1) == 0
    with pytest.raises(ValueError):
        rng.below(r, 0)
    with pytest.raises(ValueError):
        rng.randint(r, 3, 2)


def test_shuffled_is_a_permutation_and_does_not_change_the_input():
    items = list(range(20))
    result = rng.shuffled(rng.make_rng(3, "s"), items)
    assert sorted(result) == items and items == list(range(20))
    assert result != items


def test_sample_indices_are_distinct_and_in_range():
    sample = rng.sample_indices(rng.make_rng(3, "s"), 10, 4)
    assert len(set(sample)) == 4 and all(0 <= i < 10 for i in sample)
    assert sorted(rng.sample_indices(rng.make_rng(3, "s"), 5, 5)) == [0, 1, 2, 3, 4]
    with pytest.raises(ValueError):
        rng.sample_indices(rng.make_rng(3, "s"), 3, 4)


def test_sample_distinct_requires_room_and_returns_distinct_values():
    sample = rng.sample_distinct(rng.make_rng(3, "d"), 1000, 100)
    assert len(set(sample)) == 100 and all(0 <= v < 1000 for v in sample)
    with pytest.raises(ValueError):
        rng.sample_distinct(rng.make_rng(3, "d"), 10, 6)


def test_weighted_choice_follows_the_weights():
    r = rng.make_rng(1, "w")
    picks = [rng.weighted_choice(r, ["a", "b", "c"], [0, 1, 3]) for _ in range(400)]
    assert "a" not in picks
    assert picks.count("c") > picks.count("b")
    with pytest.raises(ValueError):
        rng.weighted_choice(r, ["a"], [0])


@pytest.mark.parametrize(
    ("numerator", "denominator", "expected"),
    [(0, 5, 0), (1, 2, 1), (3, 2, 2), (5, 2, 3), (18, 10, 2), (6, 10, 1), (4, 10, 0), (7, 3, 2)],
)
def test_round_half_up_division(numerator, denominator, expected):
    assert rng.round_half_up_div(numerator, denominator) == expected


def test_half_up_differs_from_bankers_rounding():
    # Python's round(2.5) is 2 (banker's rounding); the generator rounds 5/2 up to 3.
    assert rng.round_half_up_div(5, 2) == 3
    assert round(2.5) == 2


def test_largest_remainder_adds_up_and_breaks_ties_by_index():
    assert rng.largest_remainder(40, [200, 500, 300]) == [8, 20, 12]
    assert rng.largest_remainder(2000, [200, 500, 300]) == [400, 1000, 600]
    assert rng.largest_remainder(10, [333, 333, 334]) == [3, 3, 4]
    assert rng.largest_remainder(1, [500, 500, 0]) == [1, 0, 0]  # a tie goes to the lower index
    for total in range(0, 60):
        assert sum(rng.largest_remainder(total, [200, 500, 300])) == total
    with pytest.raises(ValueError):
        rng.largest_remainder(10, [500, 400])


def test_sample_distinct_skips_excluded_values():
    sample = rng.sample_distinct(rng.make_rng(3, "d"), 1000, 20, exclude=range(0, 400))
    assert all(v >= 400 for v in sample) and len(set(sample)) == 20
    with pytest.raises(ValueError):
        rng.sample_distinct(rng.make_rng(3, "d"), 1000, 20, exclude=range(0, 490))


def test_helpers_need_only_getrandbits():
    class OnlyBits:
        def __init__(self):
            self._r = random.Random(5)

        def getrandbits(self, k):
            return self._r.getrandbits(k)

    r = OnlyBits()
    assert 0 <= rng.below(r, 10) < 10
    assert sorted(rng.shuffled(r, [1, 2, 3])) == [1, 2, 3]
    assert len(rng.sample_indices(r, 6, 3)) == 3
