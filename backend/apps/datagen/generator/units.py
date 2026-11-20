"""Controlled lists for the synthetic catalog: dosage forms, routes and strength units.

Strength values are ``Decimal``. Equivalent values are equal after normalization to a base unit:
``500 mg`` and ``0.5 g`` are the same strength (plan section 4.7).
"""

from __future__ import annotations

from decimal import Decimal

# Synthetic names are built from syllables (plan section 4.7, R5): not real drug names.
_CONSONANTS = "bdfgklmnprstvz"
_VOWELS = "aeiou"
SYLLABLES: tuple[str, ...] = tuple(c + v for c in _CONSONANTS for v in _VOWELS)
NAME_SYLLABLES = 3
NAME_SPACE = len(SYLLABLES) ** NAME_SYLLABLES  # 343,000 possible names per draw

# (dosage form, allowed routes, weight). The lists are generic categories, not drug names.
DOSAGE_FORMS: tuple[tuple[str, tuple[str, ...], int], ...] = (
    ("tablet", ("oral",), 30),
    ("capsule", ("oral",), 20),
    ("syrup", ("oral",), 8),
    ("suspension", ("oral",), 4),
    ("injection", ("intravenous", "intramuscular"), 10),
    ("cream", ("topical",), 8),
    ("ointment", ("topical",), 5),
    ("eye drops", ("ophthalmic",), 5),
    ("inhaler", ("inhalation",), 5),
    ("suppository", ("rectal",), 5),
)

# Unit -> (base unit, factor to the base unit).
_TO_BASE: dict[str, tuple[str, Decimal]] = {
    "mcg": ("mg", Decimal("0.001")),
    "mg": ("mg", Decimal(1)),
    "g": ("mg", Decimal(1000)),
    "ml": ("ml", Decimal(1)),
}
STRENGTH_UNITS: tuple[str, ...] = tuple(_TO_BASE)

# Strength values used by the generator, per unit (weights decide the unit mix).
STRENGTH_CHOICES: tuple[tuple[str, tuple[int, ...], int], ...] = (
    ("mg", (5, 10, 20, 25, 40, 50, 100, 150, 200, 250, 500, 750, 1000), 70),
    ("mcg", (25, 50, 100, 200, 500), 20),
    ("g", (1, 2), 10),
)


def normalize_strength(value: Decimal, unit: str) -> tuple[Decimal, str]:
    """Value in the base unit of ``unit`` (``mg`` for mass, ``ml`` for volume), and that unit."""
    if unit not in _TO_BASE:
        raise ValueError(f"unknown strength unit: {unit!r}")
    base_unit, factor = _TO_BASE[unit]
    return (value * factor).normalize(), base_unit
