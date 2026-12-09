"""Shape of the domain types. No business logic exists yet; these tests pin the data contracts."""

import dataclasses
import inspect
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from domain import coverage, freshness, matching

MODULES = [freshness, coverage, matching]
POLICY_TYPES = [freshness.FreshnessPolicy, coverage.CoveragePolicy, matching.MatchCriteria]


def domain_classes(module):
    return [
        obj
        for _, obj in inspect.getmembers(module, inspect.isclass)
        if obj.__module__ == module.__name__
    ]


def dataclass_types():
    return [
        cls for module in MODULES for cls in domain_classes(module) if dataclasses.is_dataclass(cls)
    ]


def test_there_are_dataclasses_to_check():
    assert len(dataclass_types()) >= 12


@pytest.mark.parametrize("cls", dataclass_types(), ids=lambda c: c.__name__)
def test_dataclasses_are_frozen_and_slotted(cls):
    assert cls.__dataclass_params__.frozen
    assert hasattr(cls, "__slots__")


@pytest.mark.parametrize("cls", POLICY_TYPES, ids=lambda c: c.__name__)
def test_policies_have_no_default_values(cls):
    """Business-rule values must come from the caller.

    Q5 and Q7 are accepted in ADR-0007 (configurable per chain); parts of Q6 and Q22 are still open.
    """
    for field in dataclasses.fields(cls):
        assert field.default is dataclasses.MISSING
        assert field.default_factory is dataclasses.MISSING


def test_frozen_instances_reject_mutation():
    obs = freshness.StockObservation(quantity=5, as_of=None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        obs.quantity = 6


def test_enum_values_match_provisional_database_design():
    assert [m.value for m in freshness.FreshnessStatus] == ["fresh", "stale", "unknown"]
    assert [m.value for m in coverage.RiskLevel] == [
        "ok",
        "watch",
        "at_risk",
        "critical",
        "unknown",
    ]
    assert [m.value for m in coverage.Confidence] == ["high", "medium", "low"]
    assert {m.value for m in matching.ProductAttribute} == {
        "ingredients",
        "strength",
        "dosage_form",
        "route",
        "brand",
        "manufacturer",
        "pack_size",
    }


def test_types_carry_questionable_data_without_correcting_it():
    obs = freshness.StockObservation(quantity=-3, as_of=None)
    assert obs.quantity == -3 and obs.as_of is None
    assessment = freshness.FreshnessAssessment(status=freshness.FreshnessStatus.UNKNOWN, age=None)
    demand = coverage.DemandHistory(date(2026, 1, 1), date(2026, 1, 28), days=())
    inputs = coverage.CoverageInput(obs, assessment, demand, lead_time_days=None)
    assert inputs.lead_time_days is None and inputs.demand.days == ()


def test_policy_and_result_construction():
    policy = freshness.FreshnessPolicy(max_age=timedelta(hours=1))
    assert policy.max_age == timedelta(hours=1)
    result = coverage.CoverageResult(
        method="example",
        avg_daily_consumption=None,
        days_of_cover=None,
        risk_level=coverage.RiskLevel.UNKNOWN,
        suggested_reorder_qty=None,
        confidence=coverage.Confidence.LOW,
        stock_used=None,
        stock_freshness=freshness.FreshnessStatus.UNKNOWN,
        explanation=("no data",),
    )
    assert result.risk_level is coverage.RiskLevel.UNKNOWN
    aware = datetime(2026, 1, 1, tzinfo=UTC)
    assert freshness.StockObservation(1, aware).as_of == aware


def test_products_use_opaque_string_ids_and_are_hashable():
    ingredient = matching.IngredientStrength("paracetamol", Decimal("500"), "mg")
    product = matching.ProductProfile(
        product_id="P-001",
        ingredients=frozenset({ingredient}),
        dosage_form="tablet",
        route="oral",
        brand=None,
        manufacturer=None,
        pack_size=None,
    )
    assert isinstance(product.product_id, str)
    assert hash(product) == hash(dataclasses.replace(product))
    types = {f.name: f.type for f in dataclasses.fields(matching.AlternativeCandidate)}
    assert types["source_product_id"] in (str, "str")
    assert types["candidate_product_id"] in (str, "str")


def test_alternative_candidate_has_no_review_state():
    """Review/approval state belongs to apps/alternatives, never to the domain."""
    names = {f.name for f in dataclasses.fields(matching.AlternativeCandidate)}
    assert names == {"source_product_id", "candidate_product_id", "matched_on", "differences"}


# Functions the domain modules may hold. ``freshness`` got the Q22 rule in P3 (ADR-0013, A);
# ``coverage`` and ``matching`` stay types-only until P5/P6 add logic: extend this deliberately.
ALLOWED_FUNCTIONS = {
    "domain.freshness": {"assess_freshness", "is_timezone_aware", "_unknown"},
    "domain.coverage": set(),
    "domain.matching": set(),
}


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_domain_functions_guard(module):
    """Guard: only the agreed functions exist. Extend ``ALLOWED_FUNCTIONS`` deliberately."""
    functions = {
        name
        for name, obj in inspect.getmembers(module, inspect.isfunction)
        if obj.__module__ == module.__name__
    }
    assert functions == ALLOWED_FUNCTIONS[module.__name__]
