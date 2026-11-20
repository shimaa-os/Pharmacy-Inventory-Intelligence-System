"""``Africa/Cairo`` must load on every platform, including Linux CI (plan decision 8).

If this fails on Linux CI, work stops and a separate approval is asked for ``tzdata``.
"""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from apps.datagen.generator.config import (
    TIMEZONE,
    business_day_end_utc,
    day_start_utc,
    default_reference_time,
)


def test_cairo_time_zone_loads():
    zone = ZoneInfo(TIMEZONE)
    assert zone.key == "Africa/Cairo"
    # Standard time (UTC+2) in winter, daylight saving time (UTC+3) in summer.
    assert datetime(2026, 1, 15, 12, tzinfo=zone).utcoffset() == timedelta(hours=2)
    assert datetime(2026, 7, 15, 12, tzinfo=zone).utcoffset() == timedelta(hours=3)


def _length(day: date) -> timedelta:
    return business_day_end_utc(day) - day_start_utc(day)


def test_business_days_around_dst_changes_have_the_documented_length():
    assert _length(date(2026, 4, 23)) == timedelta(hours=24)
    assert _length(date(2026, 4, 24)) == timedelta(hours=23)  # DST starts
    assert _length(date(2026, 4, 25)) == timedelta(hours=24)
    assert _length(date(2026, 10, 28)) == timedelta(hours=24)
    assert _length(date(2026, 10, 29)) == timedelta(hours=25)  # DST ends
    assert _length(date(2026, 10, 30)) == timedelta(hours=24)


def test_noon_anchor_falls_on_the_same_business_date_on_dst_days():
    zone = ZoneInfo(TIMEZONE)
    for day in (date(2026, 4, 24), date(2026, 10, 29)):
        noon_utc = datetime(day.year, day.month, day.day, 12, tzinfo=zone).astimezone(UTC)
        assert day_start_utc(day) < noon_utc < business_day_end_utc(day)
        assert noon_utc.astimezone(zone).date() == day


def test_default_reference_time_is_after_the_end_of_the_period():
    end = date(2026, 4, 30)
    assert default_reference_time(end) == business_day_end_utc(end) + timedelta(days=5)
    assert default_reference_time(end).tzinfo is not None
