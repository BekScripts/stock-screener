---
type: reference
title: P1-T17 — Extend the operational calendar through 2028-03-31
---

# P1-T17 — Extend the operational calendar through 2028-03-31

| | |
| --- | --- |
| **Phase** | 1 (follow-up, not blocking Phase 2) |
| **Executor** | agent |
| **Depends on** | P1-T16 |
| **Branch** | `feat/p1-t17-calendar-2027` |
| **Size** | Small |
| **Must land before** | 2027-02-15, well ahead of the March month end |

## Why

Follow-up F-11. The operational calendar
(`paper_runtime/operational_calendar.py`, version
`US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2027Q1_V1`) ends on 2027-03-31. P1-T14
made `run-due` refuse any instant past it with `CALENDAR_EXHAUSTED`. On
2027-03-31 itself the decision slot opens, but the strategy refuses it, because
the calendar holds no next session to execute in. So the March 2027 decision is
lost unless the calendar reaches past it, and every run after March 31 fails.

## What to change

1. **A new calendar version** covering the existing start through
   **2028-03-31**, so every 2027 month end, December's included, has the
   session after it. For example
   `US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2028Q1_V1`. Never edit what the old
   version declares: a calendar version is a record of what was declared. If
   the code keeps only one current calendar, keep the old declaration
   reproducible (a test that the old version's sessions are unchanged) and make
   the new one current.
2. **The holidays and early closes, from NYSE's published schedule.** The
   orchestrator read NYSE's "Holidays & Trading Hours" page on 2026-12-05. Its
   2027 list is below. Verify each date against that page or an equally primary
   source (NYSE or Nasdaq) before using it, and put the source and the date you
   read it in the module's provenance string, as the current one does.

   | Date | Holiday |
   | --- | --- |
   | 2027-01-01 (Fri) | New Year's Day |
   | 2027-01-18 (Mon) | Martin Luther King, Jr. Day |
   | 2027-02-15 (Mon) | Washington's Birthday |
   | 2027-03-26 (Fri) | Good Friday |
   | 2027-05-31 (Mon) | Memorial Day |
   | 2027-06-18 (Fri) | Juneteenth (observed) |
   | 2027-07-05 (Mon) | Independence Day (observed) |
   | 2027-09-06 (Mon) | Labor Day |
   | 2027-11-25 (Thu) | Thanksgiving Day |
   | 2027-12-24 (Fri) | Christmas Day (observed) |

   Early close (1:00 p.m. ET): 2027-11-26 (Fri), the day after Thanksgiving.

   The first quarter of 2028, from the same page:

   | Date | Holiday |
   | --- | --- |
   | 2028-01-01 (Sat) | New Year's Day: **no holiday observed** (NYSE does not move it to Friday 2027-12-31, so 2027-12-31 is a full session) |
   | 2028-01-17 (Mon) | Martin Luther King, Jr. Day |
   | 2028-02-21 (Mon) | Washington's Birthday |

   No early close in that quarter. Good Friday 2028 is 2028-04-14, outside the
   range. If the source you read lists anything else in the range, use it and
   say so.
3. **Find who records the calendar version** (soak V2, the runtime binding's
   `calendar_fingerprint`, the prospective runner) and report whether a new
   version changes anything they have stored. P1-T14 found the binding's
   fingerprint is never compared; confirm that still holds. The prospective
   runner uses `NYSE_SESSION_CALENDAR_V1`, which must keep reproducing every
   frozen benchmark session (`state/do-not-change.md`): do not touch it.
4. **Document the new end.** Update the runbook's "The calendar's end" section,
   `paper-operations.md` and the state pages, and log the next extension as due
   before 2028-02-15.

## Acceptance criteria

1. Every month end from 2027-03 through 2028-02 is a session of the new
   calendar, and the session after it exists: 2027-12-31 is a session and its
   execution is 2028-01-03.
2. Each holiday above is not a session, 2027-11-26 is an early close, and
   2027-12-31 is a full session.
3. The old version's sessions are byte-identical to before (test).
4. `run-due` and the P1-T6 tick agree on every slot from 2027-03-29 to
   2027-04-05, which crosses the old end, and the March 2027 decision opens
   with its execution on 2027-04-01.
5. `make check` passes, on each commit.

## Stop and report

- `ARCHITECTURE_BLOCKED` if a stored record pins the old calendar version so
  that a new version would invalidate it.
- `HUMAN_REQUIRED` if the published schedule differs from the tables above.

## Done when

The PR is merged before 2027-02-15.
