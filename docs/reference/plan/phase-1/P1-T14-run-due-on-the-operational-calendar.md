---
type: reference
title: P1-T14 — run-due finds its slots on the operational calendar
---

# P1-T14 — `run-due` finds its slots on the operational calendar

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T6 |
| **Branch** | `fix/p1-t14-run-due-calendar` |
| **Size** | Medium |

## Why

Found by the P1-T6 agent (#51) on 2026-12-04, and confirmed by the
orchestrator.

`paper-ops run-due` builds its schedule over `_runtime_calendar`
(`cli.py`), which reads **stored benchmark bars from 400 days ago up to
today**. That calendar only knows sessions whose bar is already in the
database, so:

- with bars through yesterday, today is not a session, and no slot opens at
  09:35, 12:00 or 16:00;
- with bars through 2026-12-31, the 2027-01-04 09:35 execution does not open,
  because 2027-01-04 is not in the calendar;
- with today's bar stored mid-month, today is the **last stored session of the
  month**, so 16:00 opens a mid-month `STRATEGY_DECISION`. The strategy checks
  month end against the same calendar, so nothing downstream catches it.

The P1-T6 tick plans over `operational_calendar()` (the declared, forward NYSE
calendar in `paper_runtime/operational_calendar.py`), so it never asks for a
mid-month decision. But every `run-due` it starts picks its own slot over the
benchmark calendar, so observations never run and the first execution would be
missed. The same calendar is used by `bootstrap-runtime`, `runtime-status` and
`runtime-smoke`.

The tests did not catch it because every cycle test injects a calendar.

## What to change

1. **`run-due` uses `operational_calendar()`**, the same calendar the tick,
   soak V2 and the frozen prospective protocol use. A next session is read
   from that calendar, never `date + 1` (`state/do-not-change.md`).
2. **The same for `runtime-status` and `runtime-smoke`**, so the status the
   owner reads describes the slots `run-due` will find. Leave
   `bootstrap-runtime` as it is unless it has to change; say which and why.
3. **Past the calendar's end, refuse by name.** An instant after the last
   declared session is refused with a named code (the tick uses
   `CALENDAR_EXHAUSTED`), never treated as "nothing due".
4. **Find out what the binding's `calendar_fingerprint` and
   `schedule_fingerprint` mean today and who reads them.** The real runtime was
   bootstrapped with fingerprints of a benchmark calendar
   (`bootstrap-runtime`), and `revise_deployment` carries them into V4. Report:
   - whether anything compares them to the calendar or schedule a run uses;
   - whether switching `run-due`'s calendar changes run ids, and what that
     means for a runtime with no run in flight (the real one is KILLED and not
     armed, so none is);
   - whether the real runtime needs any change at install time (P2-T4) for
     the switch. If it does, specify it in the PR for the orchestrator; do not
     write the change into P1-T4's command here.
5. **The benchmark bars still matter for data,** not for the calendar. The
   decision reads that session's score snapshot (P1-T2's presence gate). This
   task changes where sessions come from, not what a decision needs.

## Where to look

- `src/stock_screener/cli.py`: `_runtime_calendar` and its four callers
  (`bootstrap-runtime`, `run-due`, `runtime-status`, `runtime-smoke`), and
  `soak-arm-v2`, which already uses `operational_calendar()`.
- `src/stock_screener/paper_runtime/operational_calendar.py`.
- `src/stock_screener/paper_operations/strategy_schedule.py`: `slot_for`.
- `src/stock_screener/paper_runtime/binding.py`, `bootstrap.py`, `rebind.py`
  (where the fingerprints are written and carried).
- `scripts/alphatrader_tick.py` (P1-T6): `plan_tick`, which the fixed `run-due`
  must agree with.
- `docs/reference/state/do-not-change.md` and `frozen-decisions.md`, for every
  calendar rule, before changing anything.

## Acceptance criteria

1. Through the CLI runner, with the benchmark bars ending **yesterday**:
   - at 12:00 on a session, `run-due` runs the observation;
   - at 16:00 on the last session of a month, it runs the decision;
   - at 09:35 on the session after it, it runs the execution, including
     across a year end (2026-12-31 → 2027-01-04).
2. With today's bar stored mid-month, 16:00 opens **no** decision. That test
   fails on `main`.
3. For every instant the P1-T6 tick's unit tests cover, `plan_tick` and
   `run-due` agree on whether a slot is open and which.
4. An instant after the last declared session is refused by name.
5. `runtime-status` reports the slots from the same calendar.
6. Your findings on the binding's fingerprints are in the PR, and every
   existing test passes or is changed with the reason stated.
7. `make check` passes, on each commit.

## Out of scope

- Extending the operational calendar beyond 2027-03-31. That is a separate
  task before the end of March.
- Changing slot times or windows.

## Stop and report

- `ARCHITECTURE_BLOCKED` if the switch needs a new binding version or a
  rewritten binding history.
- `HUMAN_REQUIRED` if the real runtime must be changed at install time for the
  switch and the change is not a step the owner can take with an existing
  command.

## Done when

The PR is merged. `run-due` and the tick agree on every slot, and the first
execution can open on 2027-01-04.
