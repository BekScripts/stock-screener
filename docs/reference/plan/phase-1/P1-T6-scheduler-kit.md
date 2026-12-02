---
type: reference
title: P1-T6 — A scheduler kit for the operator's Mac
---

# P1-T6 — A scheduler kit for the operator's Mac

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T2 |
| **Branch** | `feat/p1-t6-scheduler-kit` |
| **Size** | Medium |

## Why

`stock-screener paper-ops run-due` runs whichever operational slot is due, but
nothing calls it. The repository ships no scheduler. The slots are short, and
a late run is refused:

| Slot | When (America/New_York) | Window |
| --- | --- | --- |
| Execution | 09:35 on the session after a decision | 25 minutes |
| Observation | 12:00 every session | 120 minutes |
| Decision | 16:00 on the last session of the month | 30 minutes |

The decision also needs that session's score snapshot to exist before it runs,
so the daily data refresh (`run-daily`) must have finished for the session
inside the decision window.

The operator's machine is a Mac that holds the databases, `.evidence` and
`.operations`. This kit assumes it. If P2-T1 picks another machine, the
orchestrator revises this task before it starts.

## What to change

1. **A tick script**, `scripts/alphatrader_tick.py` (PEP 723, per the scripts
   skill), that the scheduler calls. Each call:
   - takes an exclusive lock, so two ticks never overlap; a second tick exits
     at once and says so;
   - runs from the repository root through `uv run`, reading configuration
     only through the application's settings (never printing a secret);
   - on the last session of the month, runs `run-daily` for the session first,
     then `run-due`;
   - otherwise runs `run-due` only;
   - takes the mode (`OBSERVE_ONLY` or `EXTERNAL_PAPER`) from one small
     operator config file, `OBSERVE_ONLY` when the file is absent;
   - writes one dated log file per day under a configurable directory;
   - exits non-zero when any step fails, and raises a macOS notification on
     failure (`osascript`), so the owner sees it;
   - treats `run-due` exiting 1 with a `BLOCKED: <code>: …` or `STOPPED: …`
     line (P1-T9) as **blocked, not failed to start**: it is never retried in
     the same tick, the notification names the code, and the run journal is
     where the owner looks next. Retrying a refused run would only repeat the
     refusal, and retrying a decision run could race the next one.
2. **launchd job templates** under `scripts/launchd/`: one `StartCalendarInterval`
   job per slot time, plus one for the month-end refresh if you keep it
   separate. Use placeholders for paths, and add a small installer step in the
   how-to (not an automatic install).
3. **A wake schedule.** Document the `pmset repeat` command that wakes the Mac
   before 09:30 and before 16:00 on weekdays, and what happens when the lid is
   closed or the Mac is on battery.
4. **The forward test rides along.** If `docs/reference/prospective-runner.md`
   and `prospective-capture.md` define when the forward-test capture commands
   must run, the tick runs them at those times too. If those docs do not say,
   report it rather than inventing a time.
5. **A how-to page**, `docs/how-to/schedule-paper-operations.md`, that takes the
   owner from a fresh clone to an installed, verified schedule. It says how to
   check that a tick ran, where the logs are, and how to turn it off.

## Where to look

- `src/stock_screener/cli.py`: `paper-ops run-due` (about line 9466) and
  `run-daily` (about line 5230).
- `src/stock_screener/paper_operations/strategy_schedule.py`: slot times and
  windows (about line 165).
- `src/stock_screener/paper_runtime/operational_calendar.py` and
  `src/stock_screener/execution/calendar.py`: how sessions and month ends are
  known. Reuse them; do not hard-code holidays.
- `docs/reference/prospective-runner.md`, `docs/reference/prospective-capture.md`.
- `.agents/skills/scripts/SKILL.md`.

## Acceptance criteria

1. The tick script's decision of what to run is a pure function of (clock,
   calendar, config), unit-tested across:
   - an ordinary session;
   - the last session of a month;
   - the session after it;
   - a weekend;
   - a market holiday;
   - a time outside every window.
2. A second concurrent tick exits without running anything.
3. A failing `run-daily` on month end stops before `run-due` and exits
   non-zero.
4. The mode defaults to `OBSERVE_ONLY` when the config file is absent, and a
   value other than `OBSERVE_ONLY` or `EXTERNAL_PAPER` is refused.
5. No secret appears in any log line (test with a settings value planted in
   the environment).
6. The launchd templates are valid plists (`plistlib` parses them) with no
   absolute path from your own machine.
7. The how-to page builds under `mkdocs build --strict` and is linked from the
   docs navigation.
8. `make check` passes.

## Out of scope

- Arming, rebinding or deploying.
- Running anything against a real account in tests.
- Any change to slot times or windows. Those are part of the reviewed schedule
  contract.

## Stop and report

- `HUMAN_REQUIRED` if the month-end refresh cannot reliably finish inside the
  decision window without a schedule change. That is an owner decision, and
  P2-T2 measures it.

## Done when

The PR is merged. The owner installs the kit in P2-T5.
