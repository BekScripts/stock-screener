"""The forward operational market calendar — an operations artefact, not research.

The research benchmark calendar is built from stored price bars, so it can only
describe sessions that already happened and it ends wherever ingestion stopped.
That is correct for research and useless for scheduling: a soak needs to know
when the next twenty sessions are, and the answer cannot come from data that
does not exist yet.

The temptation was to run `update-benchmark` so the benchmark calendar reached
far enough. That would have mutated a research artefact to solve an operations
problem, and the research record is frozen for reasons that have nothing to do
with scheduling convenience. So this is a separate, explicitly declared,
operations-owned calendar.

It carries what a schedule actually needs and the benchmark calendar never had:
the **real close time of each session**. A few sessions a year close at 13:00
ET rather than 16:00, and a calendar that recorded only session dates would let
a scheduler wait at 15:45 for a market that shut two and three-quarter hours
earlier.

Each range is a separate, versioned declaration. Extending the calendar adds a
new one and makes it current; it never edits an old one, because a soak, a
binding or a decision that recorded an old calendar's fingerprint must still be
able to reproduce it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from types import MappingProxyType
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from collections.abc import Mapping

    from stock_screener.execution import ExecutionCalendar

__all__ = [
    "CALENDAR_2026Q4_2027Q1_V1",
    "CALENDAR_2026Q4_2028Q1_V1",
    "CURRENT_CALENDAR",
    "DECLARED_CLOSURES",
    "EARLY_CLOSES",
    "OPERATIONAL_CALENDAR_VERSION",
    "REGULAR_CLOSE",
    "REGULAR_OPEN",
    "SESSION_TIMEZONE",
    "CalendarDeclaration",
    "OperationalSession",
    "operational_calendar",
    "operational_sessions",
    "require_calendar_covers",
    "session_calendar",
]

#: The exchange's zone. Named, never a fixed offset: the close moves with
#: daylight saving and a fixed -5 would be an hour wrong for most of the year.
SESSION_TIMEZONE = "America/New_York"

#: A regular session.
REGULAR_OPEN = time(9, 30)
REGULAR_CLOSE = time(16, 0)


@dataclass(frozen=True)
class CalendarDeclaration:
    """One declared version of the operational calendar.

    A version is a record of what was declared, never edited afterwards: a
    soak, a binding or a decision that recorded a calendar fingerprint must be
    able to reproduce it. Extending the range is therefore a new declaration
    beside the old one, and the old one stays in the code with its sessions
    and its fingerprint unchanged.

    Attributes:
        version: The calendar contract's name.
        range_start: The first date in range, ISO.
        range_end: The last date in range, ISO. The last session is the last
            weekday on or before it that is not a closure.
        declared_closures: Full closures in range, ISO date to holiday name,
            each listed on its observed date.
        early_closes: 13:00 ET closes in range, ISO date to reason. These are
            open sessions; only their end differs.
        provenance: Where the closures and early closes come from, and when
            the source was read.
    """

    version: str
    range_start: str
    range_end: str
    declared_closures: Mapping[str, str]
    early_closes: Mapping[str, str]
    provenance: str


#: The first declaration, 2026-10-12 to 2027-03-31. Kept exactly as declared:
#: its sessions and its fingerprint are pinned by
#: `test_p1_t17_operational_calendar.py`. The comment it was declared with,
#: still true of its range: the floating holidays were derived from the
#: published NYSE/Nasdaq rules — Thanksgiving is the fourth Thursday of
#: November; Martin Luther King Jr. Day and Washington's Birthday are third
#: Mondays; Good Friday is two days before Easter, which falls on 2027-03-28 —
#: and none of the fixed-date holidays in this range lands on a weekend, so no
#: observed-date shift applies.
CALENDAR_2026Q4_2027Q1_V1 = CalendarDeclaration(
    version="US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2027Q1_V1",
    range_start="2026-10-12",
    range_end="2027-03-31",
    declared_closures=MappingProxyType(
        {
            "2026-11-26": "Thanksgiving Day",
            "2026-12-25": "Christmas Day",
            "2027-01-01": "New Year's Day",
            "2027-01-18": "Martin Luther King Jr. Day",
            "2027-02-15": "Washington's Birthday",
            "2027-03-26": "Good Friday",
        }
    ),
    early_closes=MappingProxyType(
        {
            "2026-11-27": "day after Thanksgiving",
            "2026-12-24": "Christmas Eve",
        }
    ),
    provenance=(
        "NYSE and Nasdaq published U.S. equity market holiday and early-close "
        "schedules for 2026 and 2027. Fixed-date holidays are listed on their "
        "observed dates; floating holidays are derived from their published rules "
        "(fourth Thursday of November; third Mondays in January and February; Good "
        "Friday two days before Easter 2027-03-28) and each derivation is checked "
        "in test_p2_4_v2_session_soak.py rather than asserted here."
    ),
)

#: The second declaration, 2026-10-12 to 2028-03-31 (P1-T17). The first one's
#: dates unchanged, plus the rest of 2027 and the first quarter of 2028, so
#: every month end through February 2028 has the session after it. Three
#: fixed-date holidays in 2027 fall on a weekend and are listed on the day NYSE
#: observes them; New Year's Day 2028 falls on a Saturday and NYSE observes no
#: holiday for it, so 2027-12-31 is a full session.
CALENDAR_2026Q4_2028Q1_V1 = CalendarDeclaration(
    version="US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2028Q1_V1",
    range_start="2026-10-12",
    range_end="2028-03-31",
    declared_closures=MappingProxyType(
        {
            "2026-11-26": "Thanksgiving Day",
            "2026-12-25": "Christmas Day",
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
    ),
    early_closes=MappingProxyType(
        {
            "2026-11-27": "day after Thanksgiving",
            "2026-12-24": "Christmas Eve",
            "2027-11-26": "day after Thanksgiving",
        }
    ),
    provenance=(
        "NYSE 'Holidays & Trading Hours' (https://www.nyse.com/markets/hours-calendars), "
        "read 2026-12-05, which lists the holidays and early closes for 2026, 2027 "
        "and 2028; every closure and early close in range was checked against it. "
        "Fixed-date holidays are listed on their observed dates: Juneteenth 2027 "
        "(Saturday) on Friday 2027-06-18, Independence Day 2027 (Sunday) on Monday "
        "2027-07-05 and Christmas Day 2027 (Saturday) on Friday 2027-12-24. New "
        "Year's Day 2028 falls on a Saturday and NYSE observes no holiday for it, so "
        "2027-12-31 is a full session. NYSE lists one early close in 2027, "
        "2027-11-26, and none in the first quarter of 2028. Floating holidays follow "
        "their published rules (fourth Thursday of November; third Mondays in "
        "January and February; last Monday in May; first Monday in September; Good "
        "Friday two days before Easter 2027-03-28) and each derivation is checked in "
        "test_p1_t17_operational_calendar.py. The 2026-10-12 to 2027-03-31 dates are "
        "those of US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2027Q1_V1, unchanged."
    ),
)

#: The declaration every scheduled command runs over. One current calendar:
#: the older ones are kept for reproduction, not for scheduling.
CURRENT_CALENDAR = CALENDAR_2026Q4_2028Q1_V1

#: The calendar contract. Versioned by range, because extending it is a new
#: declaration rather than an edit — a frozen soak's calendar must never move.
OPERATIONAL_CALENDAR_VERSION = CURRENT_CALENDAR.version

#: Full closures in the current calendar's range, named so each exclusion is
#: checkable rather than implied by a gap.
DECLARED_CLOSURES: Mapping[str, str] = CURRENT_CALENDAR.declared_closures

#: Early closes in the current calendar's range, at 13:00 ET. These are **open
#: sessions** — they are eligible, they count, and the only thing that differs
#: is when they end.
EARLY_CLOSES: Mapping[str, str] = CURRENT_CALENDAR.early_closes

#: The current calendar's declared range.
RANGE_START = CURRENT_CALENDAR.range_start
RANGE_END = CURRENT_CALENDAR.range_end

#: Where the current calendar's holiday and early-close dates come from.
PROVENANCE = CURRENT_CALENDAR.provenance


@dataclass(frozen=True)
class OperationalSession:
    """One market session, with the times a scheduler actually needs.

    Attributes:
        session: The ISO date.
        opens_at_local: When trading opens, `HH:MM` in `SESSION_TIMEZONE`.
        closes_at_local: When it closes. 13:00 on an early close.
        early_close: Whether this session ends before the regular close.
        note: Why it is early, where it is.
    """

    session: str
    opens_at_local: str = "09:30"
    closes_at_local: str = "16:00"
    early_close: bool = False
    note: str = ""

    def opens_at(self) -> datetime:
        """The opening instant."""
        return self._instant(self.opens_at_local)

    def closes_at(self) -> datetime:
        """The closing instant. This is the decision instant for a month end."""
        return self._instant(self.closes_at_local)

    def _instant(self, clock: str) -> datetime:
        """Combine this session's date with a local time of day."""
        hours, _, minutes = clock.partition(":")
        return datetime.combine(
            date.fromisoformat(self.session),
            time(int(hours), int(minutes)),
            tzinfo=ZoneInfo(SESSION_TIMEZONE),
        )

    def body(self) -> dict[str, Any]:
        """Return the session's semantic content."""
        return {
            "session": self.session,
            "timezone": SESSION_TIMEZONE,
            "opens_at_local": self.opens_at_local,
            "closes_at_local": self.closes_at_local,
            "early_close": self.early_close,
            "note": self.note,
        }


def operational_sessions(
    *, declaration: CalendarDeclaration = CURRENT_CALENDAR
) -> tuple[OperationalSession, ...]:
    """Build every declared session in range, ascending.

    Weekdays minus the declared closures, with the early closes carrying a
    13:00 close. Derived from the named rules rather than typed out, so a
    reader can check the rules instead of proof-reading a list of dates — and
    the derivation itself is tested.

    Args:
        declaration: Which calendar version. The current one by default; an
            older one only to reproduce what it declared.

    Returns:
        The sessions.
    """
    closures = declaration.declared_closures
    early_closes = declaration.early_closes
    sessions: list[OperationalSession] = []
    day = date.fromisoformat(declaration.range_start)
    end = date.fromisoformat(declaration.range_end)
    while day <= end:
        iso = day.isoformat()
        if day.weekday() < 5 and iso not in closures:
            early = iso in early_closes
            sessions.append(
                OperationalSession(
                    session=iso,
                    closes_at_local="13:00" if early else "16:00",
                    early_close=early,
                    note=early_closes.get(iso, ""),
                )
            )
        day += timedelta(days=1)
    return tuple(sessions)


def session_calendar(
    *, declaration: CalendarDeclaration = CURRENT_CALENDAR
) -> dict[str, OperationalSession]:
    """Every declared session of a calendar version, by date.

    Args:
        declaration: Which calendar version; the current one by default.

    Returns:
        The sessions, keyed by ISO date.
    """
    return {row.session: row for row in operational_sessions(declaration=declaration)}


def operational_calendar(
    *, declaration: CalendarDeclaration = CURRENT_CALENDAR
) -> ExecutionCalendar:
    """Build the `ExecutionCalendar` the execution and operations layers consume.

    Args:
        declaration: Which calendar version; the current one by default.

    Returns:
        The calendar over the declared sessions. The session *times* live in
        `OperationalSession`; `ExecutionCalendar` is a membership list and is
        deliberately left that way rather than widened, so nothing in the
        frozen execution layer changes because operations learned about early
        closes.
    """
    from stock_screener.execution import ExecutionCalendar

    return ExecutionCalendar(
        sessions=tuple(row.session for row in operational_sessions(declaration=declaration)),
        name=declaration.version,
    )


def calendar_body(*, declaration: CalendarDeclaration = CURRENT_CALENDAR) -> dict[str, Any]:
    """Return a calendar version's whole semantic content, for fingerprinting.

    Args:
        declaration: Which calendar version; the current one by default.

    Returns:
        The body. Its shape is the same for every version, so an old version's
        fingerprint is reproduced exactly.
    """
    return {
        "version": declaration.version,
        "kind": "OPERATIONS_ARTEFACT_NOT_RESEARCH",
        "timezone": SESSION_TIMEZONE,
        "range_start": declaration.range_start,
        "range_end": declaration.range_end,
        "regular_open": REGULAR_OPEN.strftime("%H:%M"),
        "regular_close": REGULAR_CLOSE.strftime("%H:%M"),
        "declared_closures": dict(sorted(declaration.declared_closures.items())),
        "early_closes": dict(sorted(declaration.early_closes.items())),
        "provenance": declaration.provenance,
        "sessions": [row.body() for row in operational_sessions(declaration=declaration)],
        "derived_from_weekday_arithmetic": False,
        "benchmark_calendar_used": False,
    }


def calendar_fingerprint(*, declaration: CalendarDeclaration = CURRENT_CALENDAR) -> str:
    """Digest a declared calendar version.

    Args:
        declaration: Which calendar version; the current one by default.

    Returns:
        The digest of `calendar_body`.
    """
    from stock_screener.execution import fingerprint_of

    return fingerprint_of(calendar_body(declaration=declaration))


def require_calendar_covers(calendar: ExecutionCalendar, now: str) -> None:
    """Refuse an instant whose New York date is after a calendar's last session.

    Past the last declared session nothing can say whether a day is a session,
    a holiday or a month end. Reporting "nothing due" there would let a
    scheduler do nothing, quietly, until somebody noticed.

    Args:
        calendar: The calendar the schedule runs over.
        now: The operational instant, ISO-8601 with an offset.

    Raises:
        RuntimeBindingError: `CALENDAR_EXHAUSTED` when the instant's date in
            `SESSION_TIMEZONE` is later than the calendar's last session.
    """
    from stock_screener.paper_operations.clock import parse_instant

    from .errors import Code, RuntimeBindingError

    today = parse_instant(now).astimezone(ZoneInfo(SESSION_TIMEZONE)).date().isoformat()
    last = calendar.sessions[-1]
    if today > last:
        raise RuntimeBindingError(
            Code.CALENDAR_EXHAUSTED,
            f"calendar {calendar.name!r} ends at {last}, so {today} "
            "cannot be placed as a session, a holiday or a month end. Nothing is "
            "run; extend the calendar",
        )
