"""Deterministic random helpers (plan section 4.2).

Only ``random.Random.getrandbits`` is used, with integer arithmetic: no floating-point value ever
decides a count, and no value depends on ``hash()``, the clock or the platform.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Collection, Sequence


def derive_seed(seed: int, kind: str, *keys: object) -> int:
    """Sub-seed for one entity kind and keys, from SHA-256 (never from ``hash()``)."""
    payload = json.dumps([seed, kind, *keys], separators=(",", ":"), ensure_ascii=True)
    return int.from_bytes(hashlib.sha256(payload.encode("utf-8")).digest()[:8], "big")


def make_rng(seed: int, kind: str, *keys: object) -> random.Random:
    return random.Random(derive_seed(seed, kind, *keys))


def below(rng: random.Random, n: int) -> int:
    """Uniform integer in ``[0, n)`` by rejection sampling on ``getrandbits``."""
    if n < 1:
        raise ValueError("n must be at least 1")
    bits = n.bit_length()
    while True:
        value = rng.getrandbits(bits)
        if value < n:
            return value


def randint(rng: random.Random, low: int, high: int) -> int:
    """Uniform integer in ``[low, high]`` (both inclusive)."""
    if high < low:
        raise ValueError("high must not be below low")
    return low + below(rng, high - low + 1)


def shuffled[T](rng: random.Random, items: Sequence[T]) -> list[T]:
    """Fisher-Yates shuffle of a copy."""
    result = list(items)
    for i in range(len(result) - 1, 0, -1):
        j = below(rng, i + 1)
        result[i], result[j] = result[j], result[i]
    return result


def sample_indices(rng: random.Random, n: int, k: int) -> list[int]:
    """``k`` distinct indices out of ``range(n)``, in sampled order (partial Fisher-Yates)."""
    if not 0 <= k <= n:
        raise ValueError("k must be between 0 and n")
    pool = list(range(n))
    for i in range(k):
        j = i + below(rng, n - i)
        pool[i], pool[j] = pool[j], pool[i]
    return pool[:k]


def sample_distinct(
    rng: random.Random, space: int, k: int, exclude: Collection[int] = ()
) -> list[int]:
    """``k`` distinct integers in ``[0, space)``, none of them in ``exclude``, by rejection.

    ``space`` must be at least twice the number of values drawn plus excluded, so that rejection
    stays cheap.
    """
    if space < 2 * (k + len(exclude)):
        raise ValueError("the space is too small for this many distinct values")
    seen: set[int] = set(exclude)
    result: list[int] = []
    while len(result) < k:
        value = below(rng, space)
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def weighted_choice[T](rng: random.Random, items: Sequence[T], weights: Sequence[int]) -> T:
    """Pick an item with integer weights."""
    if len(items) != len(weights) or not items or any(w < 0 for w in weights) or sum(weights) < 1:
        raise ValueError("invalid items or weights")
    point = below(rng, sum(weights))
    for item, weight in zip(items, weights, strict=True):
        if point < weight:
            return item
        point -= weight
    raise AssertionError("unreachable")


def round_half_up_div(numerator: int, denominator: int) -> int:
    """``numerator / denominator`` rounded half up, in integer arithmetic (non-negative values)."""
    if numerator < 0 or denominator < 1:
        raise ValueError("expected a non-negative numerator and a positive denominator")
    return (2 * numerator + denominator) // (2 * denominator)


def largest_remainder(total: int, permilles: Sequence[int]) -> list[int]:
    """Split ``total`` by permille shares that add up to 1000, with no minimum.

    Each part gets the floor of its exact share; the leftover units go to the largest remainders,
    ties to the lower index. The parts always add up to ``total``.
    """
    if sum(permilles) != 1000 or any(p < 0 for p in permilles):
        raise ValueError("shares must be non-negative and add up to 1000")
    floors = [total * p // 1000 for p in permilles]
    remainders = [total * p % 1000 for p in permilles]
    leftover = total - sum(floors)
    order = sorted(range(len(permilles)), key=lambda i: (-remainders[i], i))
    for i in order[:leftover]:
        floors[i] += 1
    return floors
