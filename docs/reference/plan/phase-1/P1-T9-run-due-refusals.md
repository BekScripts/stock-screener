---
type: reference
title: P1-T9 — run-due reports a strategy refusal as a blocked run, with its cause
---

# P1-T9 — `run-due` reports a strategy refusal as a blocked run, with its cause

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T2 |
| **Branch** | `fix/p1-t9-run-due-refusals` |
| **Size** | Small |

## Why

Found in the review of P1-T2 (#33).

1. **A traceback instead of a blocked run.** In `OBSERVE_ONLY` mode the
   coordinator still calls the planner when health fails. That is deliberate:
   observe-only reports what it would have done. But for a decision slot with
   no stored snapshot, the strategy then raises `StrategyError`, and
   `paper-ops run-due` (`cli.py`, around line 9466) catches only
   `OperationsError` and `RuntimeBindingError`. The operator gets a Python
   traceback, the scheduled tick fails noisily, and the run is not recorded as
   the refusal it is. Phase 2 rehearses in `OBSERVE_ONLY` mode, so this would
   surface there.
2. **A missing input has no cause.** `REQUIRED_INPUTS_PRESENT` reports
   `missing: ['compounder_score_cross_section']` whether the score store could
   not be read or the session simply has no snapshot. These need different
   operator actions: fix the database, or run `run-daily` for the session.

## What to change

1. **A strategy refusal in `run-due` is a refused run, not a crash.**
   `paper-ops run-due` handles `StrategyError` like the other expected
   refusals:
   - a one-line `STOPPED:` or `BLOCKED:` message naming the code;
   - a non-zero exit;
   - no traceback.

   The coordinator's run record shows the run ended refused with that code, if
   the coordinator already has a terminal state for that. If it has none, stop
   and report rather than adding one.
2. **Name why the decision input is missing.** The decision's
   `compounder_score_cross_section` input distinguishes:
   - the reader being absent;
   - the store being unreadable (an exception other than the strategy's
     "no snapshot" refusal);
   - the session having no stored snapshot.

   The `REQUIRED_INPUTS_PRESENT` detail says which, in words an operator can
   act on. Keep the check's name, code and pass/fail unchanged.

## Where to look

- `src/stock_screener/cli.py`: `paper_ops_run_due_command` (around line 9466)
  and its `except` clauses.
- `src/stock_screener/paper_operations/coordinator.py`: `run_due`, and how a
  refused or blocked run is recorded.
- `src/stock_screener/paper_runtime/environment.py`:
  `_decision_cross_section` (added in P1-T2).
- `src/stock_screener/strategies/errors.py`: `StrategyError` and its codes,
  including `STRATEGY_INPUT_INCOMPLETE`.
- `tests/integration/test_p1_t2_required_inputs_gate.py`: fixtures for a
  composed runtime with and without a stored snapshot.

## Acceptance criteria

1. `paper-ops run-due` in `OBSERVE_ONLY` at a decision slot with no stored
   snapshot exits non-zero with a one-line message naming
   `STRATEGY_INPUT_INCOMPLETE`, and no traceback. Test it through the CLI
   runner.
2. The same run is recorded as refused, with that code, in the run journal.
3. The input's missing reason distinguishes "no reader", "store unreadable"
   and "no snapshot for the session", each in its own test.
4. `EXTERNAL_PAPER` behaviour from P1-T2 is unchanged: the gate blocks first and
   the strategy is never invoked.
5. `make check` passes.

## Out of scope

- Changing whether observe-only runs call the planner when health fails.
- Catching any exception type other than `StrategyError`. Unexpected errors
  should still surface.

## Stop and report

- `ARCHITECTURE_BLOCKED` if recording the refusal needs a new run state or a
  change to the run-journal contract.

## Done when

The PR is merged, before the owner starts the Phase 2 rehearsal (P2-T5).
