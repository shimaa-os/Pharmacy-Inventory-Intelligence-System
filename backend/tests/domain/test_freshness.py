"""The freshness rule (ADR-0013, Q22). Pure and database-free."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from domain.freshness import (
    FreshnessAssessment,
    FreshnessIssue,
    FreshnessPolicy,
    FreshnessStatus,
    StockObservation,
    assess_freshness,
)

NOW = datetime(2026, 4, 30, 21, 0, tzinfo=UTC)
POLICY = FreshnessPolicy(max_age=timedelta(hours=24))
FRESH, STALE, UNKNOWN = FreshnessStatus.FRESH, FreshnessStatus.STALE, FreshnessStatus.UNKNOWN


def assess(as_of, *, malformed=False, now=NOW, policy=POLICY) -> FreshnessAssessment:
    return assess_freshness(StockObservation(5, as_of, malformed), now, policy)


def test_the_status_enum_is_exactly_three_values_with_no_aging_state():
    assert [s.value for s in FreshnessStatus] == ["fresh", "stale", "unknown"]


def test_the_issue_enum_is_exactly_the_three_api_values():
    assert [i.value for i in FreshnessIssue] == ["missing_as_of", "invalid_as_of", "future_as_of"]


def test_the_same_instant_is_fresh_with_age_zero():
    result = assess(NOW)
    assert (result.status, result.age, result.issue) == (FRESH, timedelta(0), None)


def test_exactly_24_hours_is_fresh():
    result = assess(NOW - timedelta(hours=24))
    assert (result.status, result.age, result.issue) == (FRESH, timedelta(hours=24), None)


def test_one_second_over_24_hours_is_stale():
    result = assess(NOW - timedelta(hours=24, seconds=1))
    assert result.status is STALE and result.issue is None
    assert result.age == timedelta(hours=24, seconds=1)


@pytest.mark.parametrize("hours", [25, 30, 71, 72, 73, 200, 24 * 400])
def test_everything_older_than_the_limit_is_stale_there_is_no_72_hour_state(hours):
    """The 72-hour threshold of Q5 is not part of the classification (ADR-0013, D)."""
    assert assess(NOW - timedelta(hours=hours)).status is STALE


def test_a_missing_as_of_is_unknown_with_missing_as_of():
    assert assess(None) == FreshnessAssessment(UNKNOWN, None, FreshnessIssue.MISSING_AS_OF)


def test_a_timezone_naive_as_of_is_unknown_with_invalid_as_of():
    naive = datetime(2026, 4, 30, 20, 0)
    assert assess(naive) == FreshnessAssessment(UNKNOWN, None, FreshnessIssue.INVALID_AS_OF)


def test_a_malformed_as_of_is_unknown_with_invalid_as_of():
    assert assess(None, malformed=True) == FreshnessAssessment(
        UNKNOWN, None, FreshnessIssue.INVALID_AS_OF
    )


def test_malformed_wins_over_a_value_that_happens_to_be_present():
    assert assess(NOW, malformed=True).issue is FreshnessIssue.INVALID_AS_OF


def test_one_second_in_the_future_is_unknown_never_fresh_zero_tolerance():
    result = assess(NOW + timedelta(seconds=1))
    assert (result.status, result.age, result.issue) == (UNKNOWN, None, FreshnessIssue.FUTURE_AS_OF)


def test_a_far_future_as_of_is_unknown_with_future_as_of():
    assert assess(NOW + timedelta(days=400)).issue is FreshnessIssue.FUTURE_AS_OF


def test_the_offset_does_not_matter_only_the_instant():
    cairo = timezone(timedelta(hours=3))
    same_instant = datetime(2026, 5, 1, 0, 0, tzinfo=cairo)  # = 2026-04-30T21:00:00Z
    assert same_instant == NOW
    assert assess(same_instant).status is FRESH
    assert assess(same_instant - timedelta(hours=24, seconds=1)).status is STALE


def test_the_policy_value_is_used_not_a_built_in_default():
    short = FreshnessPolicy(max_age=timedelta(hours=1))
    long = FreshnessPolicy(max_age=timedelta(hours=48))
    thirty_hours_ago = NOW - timedelta(hours=30)
    assert assess(thirty_hours_ago, policy=short).status is STALE
    assert assess(thirty_hours_ago, policy=long).status is FRESH


def test_a_naive_now_is_a_programming_error():
    with pytest.raises(ValueError, match="timezone-aware"):
        assess(NOW, now=datetime(2026, 4, 30, 21, 0))


def test_the_assessment_is_a_pure_function_of_its_arguments():
    assert assess(NOW - timedelta(hours=3)) == assess(NOW - timedelta(hours=3))


@pytest.mark.parametrize(
    "as_of, malformed",
    [
        (None, False),
        (None, True),
        (datetime(2026, 4, 30, 20, 0), False),
        (NOW + timedelta(seconds=1), False),
        (NOW, False),
        (NOW - timedelta(hours=24), False),
        (NOW - timedelta(hours=24, seconds=1), False),
        (NOW - timedelta(days=90), False),
    ],
)
def test_every_unknown_has_an_issue_and_fresh_or_stale_never_have_one(as_of, malformed):
    result = assess(as_of, malformed=malformed)
    if result.status is UNKNOWN:
        assert result.issue is not None and result.age is None
    else:
        assert result.issue is None and result.age is not None
