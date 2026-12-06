"""P1-T14 — an instant past the operational calendar is refused by name."""

from __future__ import annotations

import pytest

from stock_screener.execution import ExecutionCalendar
from stock_screener.paper_runtime import RuntimeBindingError
from stock_screener.paper_runtime.operational_calendar import (
    CALENDAR_2026Q4_2027Q1_V1,
    operational_calendar,
    require_calendar_covers,
)

CALENDAR = operational_calendar()


@pytest.mark.unit
@pytest.mark.parametrize(
    "now",
    [
        "2026-10-12T09:35:00-04:00",  # the first declared session
        "2027-04-01T09:35:00-04:00",  # past the first version's end (P1-T17)
        "2028-03-31T16:00:30-04:00",  # the last declared session's decision
        "2028-04-01T03:59:59+00:00",  # still 2028-03-31 in New York
    ],
)
def test_an_instant_inside_the_calendar_is_covered(now: str) -> None:
    require_calendar_covers(CALENDAR, now)


@pytest.mark.unit
@pytest.mark.parametrize(
    "now",
    [
        "2028-04-01T00:00:00-04:00",  # midnight after the last session
        "2028-04-01T04:00:00+00:00",  # the same instant in UTC
        "2028-06-15T12:00:00-04:00",
    ],
)
def test_an_instant_after_the_last_session_is_refused_as_calendar_exhausted(now: str) -> None:
    with pytest.raises(RuntimeBindingError, match=r"^CALENDAR_EXHAUSTED: .*ends at 2028-03-31"):
        require_calendar_covers(CALENDAR, now)


@pytest.mark.unit
def test_the_first_version_is_still_exhausted_at_its_own_end() -> None:
    old = operational_calendar(declaration=CALENDAR_2026Q4_2027Q1_V1)

    with pytest.raises(RuntimeBindingError, match=r"^CALENDAR_EXHAUSTED: .*ends at 2027-03-31"):
        require_calendar_covers(old, "2027-04-01T09:35:00-04:00")


@pytest.mark.unit
def test_the_refusal_carries_its_code() -> None:
    with pytest.raises(RuntimeBindingError) as caught:
        require_calendar_covers(CALENDAR, "2028-04-03T12:00:00-04:00")

    assert caught.value.code == "CALENDAR_EXHAUSTED"


@pytest.mark.unit
def test_a_shorter_calendar_is_exhausted_at_its_own_last_session() -> None:
    short = ExecutionCalendar(sessions=("2026-12-30", "2026-12-31"), name="SHORT")

    with pytest.raises(RuntimeBindingError, match=r"^CALENDAR_EXHAUSTED: calendar 'SHORT'"):
        require_calendar_covers(short, "2027-01-04T09:35:00-05:00")


@pytest.mark.unit
def test_an_instant_before_the_first_session_is_not_refused_as_exhausted() -> None:
    # Before the range nothing is open, which `slot_for` already reports as
    # nothing due; exhaustion is about running out, not about starting.
    require_calendar_covers(CALENDAR, "2026-10-01T12:00:00-04:00")
