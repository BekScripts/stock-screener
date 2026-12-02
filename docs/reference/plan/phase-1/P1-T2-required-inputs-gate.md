---
type: reference
title: P1-T2 — Make the required-inputs gate check decision runs
---

# P1-T2 — Make the required-inputs gate check decision runs

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | — |
| **Branch** | `fix/p1-t2-required-inputs-gate` |
| **Size** | Small |

## Why

Before every run, the paper-operations coordinator checks two health gates over
the inputs the run depends on: `REQUIRED_INPUTS_PRESENT` and
`REQUIRED_INPUTS_FRESH` (`paper_operations/coordinator.py`, about line 759).
The inputs come from `AlphaTraderPaperOperationsEnvironment.required_inputs()`,
which returns an empty tuple when `score_as_of` is empty.

Production never sets `score_as_of`: `compose_operations` builds the
environment without it. So both gates evaluate `all(())` and `not []` on an
empty list and pass with nothing checked. This breaks the repository's rule
that missing safety evidence is never a clean zero.

The strategy has its own guard: `strategies/run.py` `load_bundle` refuses a
decision when no snapshot exists for the session. So this is a missing second
check rather than an open hole. The gate should not report a pass for evidence
it never saw, though, and a decision should be refused by the coordinator,
before the strategy runs, with an operator-readable reason.

## What to change

1. **Declare the input for decision runs.** When `compose_operations` builds the
   runtime for a `STRATEGY_DECISION` slot, the environment declares the score
   cross-section for that session as a required input. Its
   `source_fingerprint` comes from the stored snapshots for that date: a digest
   of the rows the strategy would read, or the existing bundle fingerprint if
   there is one. When the session has no snapshots, the fingerprint is empty
   and `REQUIRED_INPUTS_PRESENT` blocks with
   `REQUIRED_OPERATIONAL_INPUT_MISSING`.
2. **Freshness is "the same session".** The decision reads exactly the
   session's snapshot, so the honest freshness rule is that the input's
   `as_of` is that session. Express it without inventing a time window. If
   `FreshnessPolicy` can only express a number of seconds and you cannot avoid
   choosing one, stop with `HUMAN_REQUIRED` and propose the value and why.
3. **Make "no inputs" visible.** For purposes that declare no inputs
   (observation, execution), the health record states that no inputs were
   required for that purpose, rather than an unexplained pass. Do not change
   whether those runs pass.

## Where to look

- `src/stock_screener/paper_runtime/environment.py`: `score_as_of`,
  `freshness_policies`, `required_inputs` (about line 298).
- `src/stock_screener/paper_runtime/composition.py`: `compose_operations`
  (about line 206) and where it builds the environment (about line 370).
- `src/stock_screener/paper_operations/coordinator.py`: the input gates (about
  lines 759–783) and where the coordinator records inputs (about line 816).
- `src/stock_screener/paper_operations/models.py`: `OperationalInput`,
  `FreshnessPolicy`.
- `src/stock_screener/paper_operations/strategy_schedule.py`: `RunPurpose`,
  `StrategySlot`.
- `src/stock_screener/strategies/run.py`: `load_bundle`, which reads one
  session's snapshots.
- `src/stock_screener/cli.py`: `_runtime_bundle_reader` (about line 9582).

## Acceptance criteria

1. A decision run for a session with no stored snapshots is blocked by
   `REQUIRED_INPUTS_PRESENT` with `REQUIRED_OPERATIONAL_INPUT_MISSING`, and the
   strategy is never invoked.
2. A decision run for a session with snapshots passes both input gates, and the
   recorded input carries the session as `as_of` and a non-empty fingerprint
   derived from the stored rows.
3. A decision run whose stored cross-section belongs to a different session
   than the slot is blocked.
4. Observation and execution runs behave exactly as before, and their health
   record says no inputs were required for that purpose.
5. No new numeric default appears anywhere: no invented freshness window,
   threshold or limit.
6. `make check` passes.

## Out of scope

- Data freshness for observation or execution runs.
- Any change to the strategy, its bundle, or `load_bundle`'s refusal.
- Scheduling the data refresh (that is P1-T6).

## Stop and report

- `HUMAN_REQUIRED` if a freshness window in seconds cannot be avoided.
- `ARCHITECTURE_BLOCKED` if the change would alter the meaning of a recorded
  health check or a versioned coordinator contract.

## Done when

The PR is merged and blocker 3 on the project state page is marked fixed.
