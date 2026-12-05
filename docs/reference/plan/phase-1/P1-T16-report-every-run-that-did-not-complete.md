---
type: reference
title: P1-T16 — Report every run that did not complete, and say what a kill does
---

# P1-T16 — Report every run that did not complete, and say what a kill does

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T15 |
| **Branch** | `fix/p1-t16-report-unfinished-runs` |
| **Size** | Small |

## Why

Two findings from P1-T7 (#54), both confirmed by the orchestrator on
2026-12-04.

1. **A run that ends `KILLED`, `PAUSED`, `BLOCKED` or `MISSED` without raising
   exits 0.** `paper-ops run-due` prints `status : KILLED` and returns
   normally. The P1-T6 tick alerts only on a non-zero exit, so it logs `ok` and
   the owner hears nothing. Only P1-T9's refusals (`BLOCKED:` / `STOPPED:`
   lines) exit 1 today.
2. **`paper-ops kill` says it cancels orders, and it does not.** Its output
   says owned open orders are cancelled ("cancellation is attempted by the
   coordinator"), and the kill table in `docs/reference/paper-operations.md`
   says the same. But `record_cancellation_outcome` has no caller, and nothing
   on the runtime path cancels an order. The owner would trust a kill to have
   done something it did not.

## What to change

1. **`run-due` exits 1 for every run whose status is not one of the
   `COMPLETED_*` statuses**, and prints one line in P1-T9's form:
   `BLOCKED: <status>: <reason>` for `BLOCKED`, `KILLED`, `PAUSED` and `MISSED`.
   The P1-T6 tick already treats that line as blocked, not failed, and alerts
   once. "No slot is due" stays exit 0. Use the run report's own status and
   reason; invent nothing.
2. **Make the kill tell the truth.** Change the `kill` command's output and the
   kill table in `paper-operations.md` to say what a kill does: it stops every
   later run and submission from starting, it liquidates nothing, and **it
   cancels nothing at the venue**. Say that the owner cancels an open order in
   the broker's own dashboard if one needs cancelling. Do not add a
   cancellation; that is a venue mutation, and out of scope.
3. **Fix the rerun advice.** A blocked run is final for its slot
   (`RUN_ALREADY_COMPLETED`), so the "rerun" advice in the P1-T9 table of
   `paper-operations.md` does nothing within the same slot. Make it say so.
4. **Update the runbook** (`operate-paper-trading.md`) and the scheduling
   how-to to match, and keep the runbook's completeness test passing.

## Where to look

- `src/stock_screener/cli.py`: `paper_ops_run_due_command` (the `status`
  output at the end) and `paper_ops_kill_command`.
- `src/stock_screener/paper_operations/models.py`: `RunStatus`.
- `scripts/alphatrader_tick.py`: how a `BLOCKED:` line is classified.
- `docs/reference/paper-operations.md`, `docs/how-to/operate-paper-trading.md`,
  `docs/how-to/schedule-paper-operations.md`.

## Acceptance criteria

1. Through the CLI runner, a run that ends `KILLED`, `PAUSED` or `BLOCKED`
   without raising exits 1 with one `BLOCKED: <status>: …` line. A
   `COMPLETED_*` run exits 0. Each case fails on `main` where it should.
2. The tick, given that output, alerts once and does not retry (extend its
   tests; do not change its classification rule unless it has to change).
3. The `kill` command's output contains no claim that anything is cancelled,
   and a test pins that.
4. The runbook's completeness test passes.
5. `make check` passes, on each commit.

## Out of scope

- Cancelling orders on a kill.
- Retrying a blocked slot within its window. That is an owner decision
  (follow-up F-14).

## Done when

The PR is merged. Every run that did not complete reaches the owner's phone,
and a kill claims only what it does.
