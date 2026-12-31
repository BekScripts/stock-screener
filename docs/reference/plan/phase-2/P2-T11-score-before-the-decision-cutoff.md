---
type: reference
title: P2-T11 — Score the decision session before its cutoff
---

# P2-T11 — Score the decision session before its cutoff

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | agent |
| **Depends on** | P2-T9 |
| **Branch** | `fix/p2-t11-pre-open-decision-scores` |
| **Size** | Medium |
| **Due** | merged by 2027-01-15, so it can be installed and checked before the 2027-01-29 decision |

## Why

The month-end decision slot cannot succeed as scheduled. Reading the code:

- The strategy admits a score only if its `calculated_at` is at or before the
  decision instant, 16:00 New York on the decision session
  (`StrategyInputBundle.require_admissible`). There is no fallback to an older
  score. This rule is correct and does not change.
- The decision reads the cross-section dated the decision session.
- `calculated_at` is the instant the row is written, and the score upsert
  overwrites it whenever a day is scored again.
- The nightly fundamentals refresh (P2-T9) does not score.
- The decision tick, which fires at 16:00, runs `run-daily --skip-fundamentals`
  first and `run-due` second.

So every row the decision reads was written after 16:00, and the decision is
refused with `STRATEGY_INPUT_AFTER_DECISION_TIME` every month. The refusal is
fail-closed: no decision is persisted and nothing is executed. Since no retry
can help (a retry would score again, after 16:00), the December 2026 decision
is skipped by owner decision. The first paper decision is now 2027-01-29.

The fix moves scoring, not the rule. On the last session of a month the
cross-section is scored before the market opens, from the previous session's
closing prices, and the 16:00 tick runs `run-due` only. That is what the bound
score-availability profile (`OPERATIONAL_COMPOUNDER_SCORE_AVAILABILITY_V1`)
already describes: a score computed before the cutoff that may read only the
previous session's bars. Nothing about admissibility, the profile or the
binding changes.

## What to change

1. **A pre-open scoring step in the tick.** In `scripts/alphatrader_tick.py`,
   `plan_tick` gains one case. When no runtime slot is open, today is a
   session, today is the last session of its month (use the strategy's own
   `is_decision_session` over the same calendar; never weekday arithmetic), and
   the local time is at or after 08:30 and before 09:25 New York, the plan is
   `run-daily --skip-fundamentals` alone, with a purpose of its own (for example
   `PRE_DECISION_SCORE`) that the log and the dry run print. This is a tick
   concept only: it adds no slot to the runtime's schedule, so the bound
   schedule and its fingerprint are untouched. Everything the tick does for any
   step (NTP check, lock, dated log, one alert on failure, no retry) applies to
   it unchanged.

2. **The decision slot runs `run-due` only.** On the last session of the month
   the 16:00 plan is `run-due`, exactly as every other open slot. `RUN_DAILY`
   is no longer run by any runtime slot.

3. **A timer.** `scripts/systemd/alphatrader-tick-prescore.timer`, firing
   `alphatrader-tick.service` Monday to Friday at 08:30 `America/New_York`,
   `Persistent=false`, `AccuracySec=1s`, following the other tick timers. On a
   day that is not the last session of a month the tick it starts finds nothing
   due and exits 0. Correct the comment in
   `alphatrader-tick-decision.timer`, which says the refresh is the first step
   of the decision tick.

4. **Docs.**
   - The scheduling how-to: the new timer, how to install and enable it, and
     the decision-day sequence (02:15 refresh, 08:30 scoring, 16:00 decision).
   - The operator runbook: on a decision session, never run `run-daily` or
     `score` by hand between 09:25 and the decision run's end, because a re-score
     re-stamps every row after the cutoff and the decision is refused. If the
     08:30 step alerts, it may be run again by hand before 09:25 only.
   - `state/regression-requirements.md`: one table for P2-T11.
   - `state/known-limitations.md`: update the P2-T9 entry. A decision uses the
     previous session's closing prices and the fundamentals stored by that
     night's refresh.

## Where to look

- `scripts/alphatrader_tick.py`: `RUN_DAILY`, `DECISION_PURPOSE`, `plan_tick`,
  the dry run, and the code that treats a `RUN_DAILY` failure as stopping
  `run-due`.
- `src/stock_screener/strategies/compounder_monthly.py`: `is_decision_session`
  and `decision_instant_for`.
- `src/stock_screener/strategies/models.py`: `require_admissible`.
- `src/stock_screener/strategies/run.py`: the reader that builds a bundle from
  stored scores.
- `src/stock_screener/paper_runtime/environment.py`: `_decision_cross_section`.
- `packages/data-access/src/data_access/repositories.py`: the score upsert and
  `_utcnow`.
- `src/stock_screener/paper_runtime/profiles.py`:
  `score_availability_profile`. Read it; do not change it.
- `scripts/systemd/` and `tests/integration/test_alphatrader_systemd_units.py`.
- `docs/how-to/schedule-paper-operations.md` and
  `docs/how-to/operate-paper-trading.md`.

## Acceptance criteria

Every test uses synthetic data: a temporary database, a fixed calendar, a
frozen clock and the mock providers. None touches the network, a real database,
`.operations/`, `.evidence/` or the real runtime.

1. **Plans.** `plan_tick` on the last session of a month returns
   `run-daily --skip-fundamentals` alone at 08:30 and at 09:24:59, nothing at
   08:29:59 and at 09:25, and `run-due` alone at 16:00. On a session that is not
   the last of its month it returns nothing at 08:30. On a month whose last
   weekday is a holiday, the step falls on the calendar's last session, not on
   the weekday. No plan at any instant contains `run-daily` together with
   `run-due`, and no runtime slot's plan contains `run-daily`.
2. **The window cannot slide.** Either bound of the 08:30 to 09:25 window
   moved, or the month-end check removed, fails a test. Show in the PR that you
   tried each.
3. **The sequence decides.** An integration test writes a synthetic
   cross-section for the decision session through the real score repository
   with the clock frozen at 08:30 New York on that session, reads it back
   through the same reader the runtime hands the strategy, and decides at the
   session's close: a decision is produced. Then it writes the same
   cross-section again with the clock at 16:01 New York and decides: refused
   with `STRATEGY_INPUT_AFTER_DECISION_TIME`, and no older row substituted.
   This is the test that was missing: it exercises the order the schedule
   runs things in, not each part alone.
4. **The rule is unchanged.** The admissibility check still refuses a record
   computed one second after the cutoff and admits one computed at the cutoff.
   Changing `>` to `>=` in the comparison, or removing the check, fails a test.
   `score_availability_profile()` and its fingerprint are byte-identical to
   `main`.
5. **A missed step fails closed.** With no cross-section dated the decision
   session, the decision slot blocks on the missing required input. It never
   reads the previous session's cross-section.
6. **Failure handling.** A failed 08:30 `run-daily` alerts once and exits
   non-zero; nothing else runs in that tick. A held lock at 08:30 exits 3, as
   for any tick.
7. **The dry run** prints the pre-open step at 08:30 on a month's last session
   and `run-due` alone at 16:00.
8. **Units.** The new timer parses, fires Monday to Friday at 08:30
   `America/New_York` with `Persistent=false`, and starts
   `alphatrader-tick.service`. No absolute path from your own machine appears.
9. Docs build under `mkdocs build --strict`.
10. `make check` passes, and every commit passes on its own.

## Out of scope

- Changing `require_admissible`, the decision instant, the availability
  profile, the score formula, `score_version`, the UTC score date (F-22) or how
  `calculated_at` is stamped.
- Recording a second "knowledge time" on a score.
- Any make-up or backfilled decision for a missed month, and retrying a blocked
  slot (F-14).
- The runtime's bound schedule, its binding, any rebind, arm, mode change or
  install, and anything on the operations machine.
- The daily digest (P2-T8) and switching to paper execution (P3-T1).
- Editing anyone's `.env` or config file.

## Stop and report

- If the pre-open step cannot be planned without adding a slot to the runtime's
  bound schedule or changing any bound fingerprint, stop: that is a rebind and
  needs the owner (`ARCHITECTURE_BLOCKED`).
- If the price stage, run before the open, could store a bar dated the decision
  session, report it rather than adding a date cut-off of your own.
- State in the PR, from the code, whether running the runtime from a commit
  newer than the one recorded in its binding is refused, and so whether
  installing this change needs a rebind. Do not change the binding to find out.
- If any existing test depends on the decision slot running `run-daily`, list
  it and say how you changed it.

## Amendment (orchestrator ruling, 2026-12-31)

The second stop condition above was met: run before the open, the price stage
would store, and scoring would read, a partial bar dated the decision session if
the vendor returned one. The work was stopped and reported. The ruling, which
replaces that stop condition and adds to *What to change*:

1. **A narrow, optional cutoff.** `run-daily` gains `--bars-before-score-date`.
   With it, no bar dated on or after the score date is used, for companies and
   for the benchmark alike:
   - **fetch and storage**: the request ends on the day before, and a later bar
     the vendor returns anyway is dropped before it is stored;
   - **read**: scoring ignores such a bar already in the database;
   - **re-score**: `enrich_candidates` accepts the same bound.
2. **Enrichment is skipped under the option**, whatever provider is configured,
   and `run-daily` prints `enrichment: skipped (--bars-before-score-date)`. A
   vendor's market cap carries no date, so it could put a later price into scores
   that rest on the previous close. The owner approved this correction on
   2026-12-31. The re-score bound in item 1 stays as a guard; `run-daily` does
   not reach it.
3. **The pre-open step runs**
   `run-daily --skip-fundamentals --bars-before-score-date`. Read the shorter
   command in *What to change* and acceptance criterion 1 as this one.
4. **The tick keeps its window re-check** immediately before any `run-due`,
   including the 16:00 one that now runs alone. A window that closed after the
   tick planned runs nothing, exits non-zero and alerts once.
5. **Nothing else moves.** Without the option every caller behaves as before.
   The score formula and `score_version`, the admissibility rule, the
   availability profile, the runtime's schedule and binding, and every bound
   fingerprint are unchanged.

## Done when

The PR is merged. Installing it, enabling the timer and the first check on the
operations machine are separate owner steps, done only when the owner
authorises them.
