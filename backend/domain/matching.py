"""Medication matching: which products could be proposed as alternatives? (FR-11, FR-12)

Types only. Planned contract (P6)::

    find_alternatives(source: ProductProfile, candidates: Sequence[ProductProfile],
                      criteria: MatchCriteria) -> tuple[AlternativeCandidate, ...]

Matching only PROPOSES candidates. Review state (pending/approved/rejected) belongs to the
alternatives workflow in ``apps/alternatives``, not to the domain, and nothing is ever applied
automatically: a pharmacist must review every suggestion.
Q6 (ADR-0007, 2026-11-19): the matching rule is decided (same ingredient set, strength, dosage
form and route; everything else excluded). Still open: who signs off pharmaceutically, and
whether biologics or controlled drugs are excluded. ``MatchCriteria`` still has no default.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class ProductAttribute(Enum):
    INGREDIENTS = "ingredients"
    STRENGTH = "strength"
    DOSAGE_FORM = "dosage_form"
    ROUTE = "route"
    BRAND = "brand"
    MANUFACTURER = "manufacturer"
    PACK_SIZE = "pack_size"


@dataclass(frozen=True, slots=True)
class IngredientStrength:
    ingredient: str
    strength_value: Decimal
    strength_unit: str


@dataclass(frozen=True, slots=True)
class ProductProfile:
    """Comparable description of a product. ``product_id`` is opaque (not a database id)."""

    product_id: str
    ingredients: frozenset[IngredientStrength]
    dosage_form: str
    route: str
    brand: str | None
    manufacturer: str | None
    pack_size: str | None


@dataclass(frozen=True, slots=True)
class MatchCriteria:
    """Attributes that must match for a candidate to be proposed. No default (Q6, pharmacist)."""

    must_match: frozenset[ProductAttribute]


@dataclass(frozen=True, slots=True)
class AlternativeCandidate:
    source_product_id: str
    candidate_product_id: str
    matched_on: frozenset[ProductAttribute]
    differences: frozenset[ProductAttribute]
