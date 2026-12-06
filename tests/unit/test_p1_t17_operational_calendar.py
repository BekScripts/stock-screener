"""P1-T17 — the operational calendar extended through 2028-03-31.

`US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2027Q1_V1` ended on 2027-03-31, so the
March 2027 decision had no session to execute in and every run after it was
refused as `CALENDAR_EXHAUSTED`. The extension is a second declaration beside
the first, never an edit of it: a soak, a binding or a decision that recorded
the first one's fingerprint must still be able to reproduce it.

The dates were checked against NYSE's "Holidays & Trading Hours" page, read
2026-12-05. The floating holidays are also checked here against their published
rules, because a wrong rule fails a test where a typo in a list of dates would
not.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta

import pytest

from stock_screener.paper_runtime.operational_calendar import (
    CALENDAR_2026Q4_2027Q1_V1,
    CALENDAR_2026Q4_2028Q1_V1,
    CURRENT_CALENDAR,
    DECLARED_CLOSURES,
    EARLY_CLOSES,
    OPERATIONAL_CALENDAR_VERSION,
    CalendarDeclaration,
    calendar_fingerprint,
    operational_calendar,
    operational_sessions,
    session_calendar,
)
from stock_screener.strategies import is_decision_session

pytestmark = pytest.mark.unit

OLD = CALENDAR_2026Q4_2027Q1_V1
NEW = CALENDAR_2026Q4_2028Q1_V1

#: Computed on `main` at a257ba3, before this change, from the only calendar the
#: module then declared. They are what every record made under it holds.
OLD_CALENDAR_FINGERPRINT = "582eebd1b4f1d1642368ee9c7d5da66d6f8aa8aa9a185bb61cb1fa76ae9e478c"
OLD_EXECUTION_CALENDAR_FINGERPRINT = (
    "47d72340ca15589fb06f15166455edae8ac7a33ee66a38c3a454ace8d987e232"
)
OLD_SESSIONS_SHA256 = "9a05544a5b4dfa5e20364f5d760e986e7a4cf71cb4a035770778fe2391c42967"

#: Every month end from March 2027 to February 2028, and the session after it.
MONTH_ENDS = (
    ("2027-03-31", "2027-04-01"),
    ("2027-04-30", "2027-05-03"),
    ("2027-05-28", "2027-06-01"),  # 2027-05-31 is Memorial Day
    ("2027-06-30", "2027-07-01"),
    ("2027-07-30", "2027-08-02"),
    ("2027-08-31", "2027-09-01"),
    ("2027-09-30", "2027-10-01"),
    ("2027-10-29", "2027-11-01"),
    ("2027-11-30", "2027-12-01"),
    ("2027-12-31", "2028-01-03"),  # 2028-01-01 is a Saturday and not observed
    ("2028-01-31", "2028-02-01"),
    ("2028-02-29", "2028-03-01"),  # 2028 is a leap year
)

#: NYSE's 2027 and first-quarter 2028 closures, as its page lists them.
NYSE_CLOSURES_2027_2028Q1 = {
    "2027-01-01": "New Year's Day",
    "2027-01-18": "Martin Luther King Jr. Day",
    "2027-02-15": "Washington's Birthday",
    "2027-03-26": "Good Friday",
    "2027-05-31": "Memorial Day",
    "2027-06-18": "Juneteenth National Independence Day (observed)",
    "2027-07-05": "Independence Day (observed)",
    "2027-09-06": "Labor Day",
    "2027-11-25": "Thanksgiving Day",
    "2027-12-24": "Christmas Day (observed)",
    "2028-01-17": "Martin Luther King Jr. Day",
    "2028-02-21": "Washington's Birthday",
}


def _sessions_sha256(declaration: CalendarDeclaration) -> str:
    rows = operational_sessions(declaration=declaration)
    payload = json.dumps([row.body() for row in rows], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _easter(year: int) -> date:
    """Gregorian Easter Sunday, by the anonymous (Meeus/Jones/Butcher) algorithm."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * l_) // 433
    month = (h + l_ - 7 * m + 90) // 25
    day = (h + l_ - 7 * m + 33 * month + 19) % 32
    return date(year, month, day)


# --------------------------------------------------------------------------- #
# AC3 — the old version is unchanged
# --------------------------------------------------------------------------- #


def test_the_old_version_reproduces_its_recorded_calendar_fingerprint() -> None:
    assert calendar_fingerprint(declaration=OLD) == OLD_CALENDAR_FINGERPRINT


def test_the_old_version_reproduces_its_execution_calendar_fingerprint() -> None:
    calendar = operational_calendar(declaration=OLD)

    assert calendar.name == "US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2027Q1_V1"
    assert calendar.fingerprint() == OLD_EXECUTION_CALENDAR_FINGERPRINT


def test_the_old_versions_sessions_are_byte_identical() -> None:
    rows = operational_sessions(declaration=OLD)

    assert (len(rows), rows[0].session, rows[-1].session) == (117, "2026-10-12", "2027-03-31")
    assert _sessions_sha256(OLD) == OLD_SESSIONS_SHA256


def test_a_declared_version_cannot_be_edited_in_place() -> None:
    with pytest.raises(TypeError, match="does not support item assignment"):
        OLD.declared_closures["2027-03-31"] = "edited"  # type: ignore[index]


# --------------------------------------------------------------------------- #
# the new version is current, and keeps every old session
# --------------------------------------------------------------------------- #


def test_the_new_version_is_the_current_calendar() -> None:
    assert CURRENT_CALENDAR is NEW
    assert OPERATIONAL_CALENDAR_VERSION == "US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2028Q1_V1"
    assert operational_calendar().name == OPERATIONAL_CALENDAR_VERSION
    assert DECLARED_CLOSURES is NEW.declared_closures
    assert EARLY_CLOSES is NEW.early_closes


def test_the_new_version_runs_from_the_old_start_to_2028_03_31() -> None:
    rows = operational_sessions()

    assert (rows[0].session, rows[-1].session) == ("2026-10-12", "2028-03-31")


def test_the_new_version_keeps_every_old_session_exactly() -> None:
    old = [row.body() for row in operational_sessions(declaration=OLD)]
    new = [row.body() for row in operational_sessions() if row.session <= OLD.range_end]

    assert new == old


def test_the_new_version_has_its_own_fingerprint() -> None:
    assert calendar_fingerprint() != OLD_CALENDAR_FINGERPRINT


def test_the_provenance_names_the_source_and_the_date_it_was_read() -> None:
    assert "https://www.nyse.com/markets/hours-calendars" in NEW.provenance
    assert "read 2026-12-05" in NEW.provenance


# --------------------------------------------------------------------------- #
# AC1 — every month end through February 2028 has the session after it
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("decision", "execution"), MONTH_ENDS)
def test_each_month_end_is_a_decision_session_with_a_session_after_it(
    decision: str, execution: str
) -> None:
    calendar = operational_calendar()

    assert is_decision_session(decision, calendar=calendar)
    assert calendar.next_session(decision) == execution


def test_the_month_ends_from_march_2027_to_february_2028_are_exactly_these() -> None:
    calendar = operational_calendar()

    found = [
        session
        for session in calendar.sessions
        if "2027-03" <= session[:7] <= "2028-02" and is_decision_session(session, calendar=calendar)
    ]

    assert found == [decision for decision, _ in MONTH_ENDS]


def test_the_2027_year_end_decision_executes_on_2028_01_03() -> None:
    assert operational_calendar().next_session("2027-12-31") == "2028-01-03"


def test_2027_12_31_is_a_full_session() -> None:
    row = session_calendar()["2027-12-31"]

    assert (row.closes_at_local, row.early_close) == ("16:00", False)
    assert "2027-12-31" not in DECLARED_CLOSURES


def test_no_month_end_in_range_is_an_early_close() -> None:
    # S1.0's decision instant is 16:00, so an early-close month end would be a
    # contract conflict. There is none in range; this says so rather than
    # leaving it to be noticed.
    calendar = operational_calendar()
    rows = session_calendar()

    early_month_ends = [
        session
        for session in calendar.sessions
        if is_decision_session(session, calendar=calendar) and rows[session].early_close
    ]

    assert early_month_ends == []


# --------------------------------------------------------------------------- #
# AC2 — the holidays and the early close, as NYSE publishes them
# --------------------------------------------------------------------------- #


def test_the_declared_closures_after_the_old_range_are_nyses_list() -> None:
    added = {day: name for day, name in DECLARED_CLOSURES.items() if day > OLD.range_end}
    listed = {day: name for day, name in NYSE_CLOSURES_2027_2028Q1.items() if day > OLD.range_end}

    assert added == listed


@pytest.mark.parametrize("holiday", sorted(NYSE_CLOSURES_2027_2028Q1))
def test_each_holiday_is_not_a_session(holiday: str) -> None:
    assert holiday not in session_calendar()
    assert DECLARED_CLOSURES[holiday] == NYSE_CLOSURES_2027_2028Q1[holiday]


@pytest.mark.parametrize(
    ("holiday", "weekday", "nth"),
    [
        ("2027-01-18", 0, 3),  # MLK Day: third Monday of January
        ("2027-02-15", 0, 3),  # Washington's Birthday: third Monday of February
        ("2027-09-06", 0, 1),  # Labor Day: first Monday of September
        ("2027-11-25", 3, 4),  # Thanksgiving: fourth Thursday of November
        ("2028-01-17", 0, 3),
        ("2028-02-21", 0, 3),
    ],
)
def test_each_nth_weekday_holiday_matches_its_rule(holiday: str, weekday: int, nth: int) -> None:
    day = date.fromisoformat(holiday)

    assert day.weekday() == weekday
    assert (day.day - 1) // 7 + 1 == nth


def test_memorial_day_2027_is_the_last_monday_of_may() -> None:
    day = date.fromisoformat("2027-05-31")

    assert day.weekday() == 0
    assert (day + timedelta(days=7)).month == 6


def test_good_friday_2027_is_two_days_before_easter() -> None:
    assert date.fromisoformat("2027-03-26") == _easter(2027) - timedelta(days=2)


def test_good_friday_2028_falls_after_the_range() -> None:
    good_friday = _easter(2028) - timedelta(days=2)

    assert good_friday == date(2028, 4, 14)
    assert good_friday.isoformat() > NEW.range_end


@pytest.mark.parametrize(
    ("holiday", "observed"),
    [
        ("2027-06-19", "2027-06-18"),  # Juneteenth, a Saturday
        ("2027-07-04", "2027-07-05"),  # Independence Day, a Sunday
        ("2027-12-25", "2027-12-24"),  # Christmas Day, a Saturday
    ],
)
def test_a_weekend_holiday_is_closed_on_its_observed_weekday(holiday: str, observed: str) -> None:
    assert date.fromisoformat(holiday).weekday() >= 5
    assert observed in DECLARED_CLOSURES
    assert observed not in session_calendar()


def test_new_years_day_2028_moves_to_no_weekday() -> None:
    # It falls on a Saturday and NYSE observes no holiday for it.
    assert date(2028, 1, 1).weekday() == 5
    assert "2027-12-31" in session_calendar()
    assert not any(day.startswith("2028-01-0") for day in DECLARED_CLOSURES)


def test_2027_11_26_closes_at_thirteen_hundred() -> None:
    row = session_calendar()["2027-11-26"]

    assert (row.closes_at_local, row.early_close) == ("13:00", True)
    assert row.closes_at().strftime("%H:%M %Z") == "13:00 EST"


def test_the_only_early_close_added_is_the_day_after_thanksgiving_2027() -> None:
    added = {day: note for day, note in EARLY_CLOSES.items() if day > OLD.range_end}

    assert added == {"2027-11-26": "day after Thanksgiving"}


def test_every_weekday_in_range_that_is_not_a_closure_is_a_session() -> None:
    start = date.fromisoformat(NEW.range_start)
    days = (start + timedelta(days=n) for n in range(800))
    expected = {
        day.isoformat()
        for day in days
        if day.isoformat() <= NEW.range_end
        and day.weekday() < 5
        and day.isoformat() not in DECLARED_CLOSURES
    }

    assert set(session_calendar()) == expected
