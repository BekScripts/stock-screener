---
type: reference
title: P1-T18 — Three things the owner must be able to see before arming
---

# P1-T18 — Three things the owner must be able to see before arming

| | |
| --- | --- |
| **Phase** | 1 (follow-up; must land before P3-T1, arming for paper execution) |
| **Executor** | agent |
| **Depends on** | P1-T17 |
| **Branch** | `fix/p1-t18-pre-arming-visibility` |
| **Size** | Medium |

## Why

Three follow-ups from Phase 1 reviews. Each lets something wrong stay out of
the owner's sight, which matters once the runtime places orders.

1. **F-7 (from #46). `runtime-status` shows `COMPLETE` for a tampered risk
   policy.** P1-T12 pinned the risk policy at composition, so a runtime whose
   `risk_policy.json` is not the bound one refuses to run. But
   `paper-ops runtime-status`, and the post-install summary of
   `deployment-install`, call `operator_input_status` **without the binding**,
   so they check only that the file exists. The screen the owner reads before
   arming says all is well while composition refuses.
2. **F-4 (from #38). A runtime refusal from the planner leaves no `BLOCKED`
   record.** The coordinator records a refusal as a `BLOCKED` run only for the
   exception types it is handed, and the composition hands it only
   `StrategyError` (`composition.py`, `refusals=(StrategyError,)`). A
   `RuntimeBindingError` raised while planning or before submitting
   (`FILLS_AWAITING_SETTLEMENT`, `BATCH_EXCEEDS_EXECUTION_WINDOW`, a fill
   admission refusal) escapes: `run-due` prints `STOPPED:` and exits 1, so the
   owner is alerted, but the run journal never records why, and the run is left
   in its last state.
3. **F-2 (from #37). An order stuck outstanding raises no incident.** An order
   the venue reports terminal in a state the order lifecycle cannot move to
   stays outstanding, and every later plan is refused with
   `FILLS_AWAITING_SETTLEMENT`. That fails closed, but nothing names the order
   or opens an incident, so the refusal repeats every month with no pointer to
   its cause.

## What to change

1. **F-7.** `runtime-status` and the install's post-install summary pass the
   active binding to `operator_input_status`, so a file refused at its pin is
   listed as refused, not present. Their wording must match what composition
   would do.
2. **F-4.** Record a runtime refusal as a `BLOCKED` run, **but only where
   nothing has been sent.** First list every `RuntimeBindingError` code the
   planner and the submission authority can raise, and for each say whether it
   can be raised after the first order of a batch has been sent to the venue.
   - A refusal raised before any order is sent is recorded `BLOCKED` with its
     code, exactly as a strategy refusal is (P1-T9), and still printed and
     exited 1.
   - A refusal that can be raised after an order was sent must **not** be
     recorded as a clean `BLOCKED`: the run's state has to show orders went out.
     If the existing states can't say that, stop with `ARCHITECTURE_BLOCKED`
     and report the list.
   - Hand the coordinator the right exception types from the composition root;
     do not import runtime types into `paper_operations`.
3. **F-2.** When settlement finds an owned order the venue reports terminal but
   the lifecycle cannot reach, open one incident naming the order (client id,
   venue state, journal state). It blocks, because new plans are already
   refused, and it is resolved by the operator with `paper-ops incident
   resolve` (P1-T15). Re-detection of the same order reopens the same incident
   rather than opening another. Do not change the lifecycle's transitions.
4. **The runbook** gains the new incident's reason code (its completeness test
   will demand it), and its rows for the codes in item 2 say the run is recorded.

## Where to look

- `src/stock_screener/paper_runtime/operator_inputs.py`:
  `operator_input_status(binding=…)` (P1-T12).
- `src/stock_screener/cli.py`: `runtime-status`, `deployment-install`'s summary.
- `src/stock_screener/paper_runtime/composition.py`: `refusals=`.
- `src/stock_screener/paper_operations/coordinator.py`: how a refusal becomes
  a `BLOCKED` run (P1-T9).
- `src/stock_screener/paper_runtime/submission.py`, `settlement.py`,
  `orchestration.py`: every `RuntimeBindingError` they raise.
- `src/stock_screener/paper_operations/incidents.py`: opening, reopening and
  blocking incidents.

## Acceptance criteria

1. `runtime-status` on a V4 runtime whose risk policy differs from the bound one
   reports it refused at its pin, and so does the install summary. Fails on
   `main`.
2. Your classification of every `RuntimeBindingError` code is in the PR, with
   the file and line that raises it.
3. Each pre-send refusal (at least `FILLS_AWAITING_SETTLEMENT` and
   `BATCH_EXCEEDS_EXECUTION_WINDOW`) is recorded as a `BLOCKED` run with its
   code, sends nothing, exits 1 and alerts once. Fails on `main`.
4. A refusal after an order was sent is never recorded as a clean `BLOCKED`
   (test, or the `ARCHITECTURE_BLOCKED` report).
5. A stuck order opens exactly one blocking incident naming it, re-detection
   reopens the same one, and `incident resolve` closes it.
6. The runbook's completeness test passes.
7. `make check` passes, on each commit.

## Out of scope

- Changing the order lifecycle's transitions, the kill switch or the incident
  model.
- Retrying a blocked slot (F-14, an owner decision).

## Stop and report

- `ARCHITECTURE_BLOCKED` as in item 2.

## Done when

The PR is merged before P3-T1.
