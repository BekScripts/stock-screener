---
type: reference
title: P1-T10 — Admit every fill, in time order, including fills reported late
---

# P1-T10 — Admit every fill, in time order, including fills reported late

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T8 |
| **Branch** | `fix/p1-t10-admit-every-fill` |
| **Size** | Medium; **highest priority in Phase 1** |

## Why

Found while reviewing P1-T8 (#35). The first real execution sends well over a
hundred market orders at 09:35 (the top decile of the eligible part of a
1,821-name universe). Two defects in how the runtime books their fills would
stop it.

**1. Fills from different orders arrive interleaved in time, and the book
refuses out-of-order fills.** `RuntimeSubmissionAuthority._ingest`
(`paper_runtime/submission.py`, around line 585) admits all of order 1's fills,
then all of order 2's, and so on. The ledger refuses any event that takes
effect before the last one it recorded (`EVENT_TIME_REGRESSION`,
`portfolio_accounting/ledger.py` around line 366), and a fill's `effective_at`
is the venue's execution time. If order 1 has a partial fill at 09:35:20 and
order 2 filled at 09:35:10, admitting order 1 first makes order 2's fill a
regression. The run then fails with `ACCOUNTING_ADMISSION_FAILED`, after the
orders are already at the venue.

**2. Fills not yet reported are never admitted.** `_ingest` runs once, right
after the last order is sent (around line 350), and nothing else on the runtime
path reads fills. Grep for `fills_evidence` and `admit_fill`: the only runtime
caller is that one pass. A market order that fills a second after the pass, or
the rest of a partial fill, never reaches the book.

Since P1-T1, the next reconciliation compares quantities. So the book holding
less than the venue is `BREAKS_BLOCKING`, and the runtime halts.

P1-T8's end-to-end test passes only because its scripted venue fills every
order at once and on one clock.

## What to change

The required outcome is **every venue fill for the runtime's orders admitted to
the book exactly once, in execution-time order across all orders, with none
lost because it was reported late**. The mechanism is yours to choose. Two
designs that would satisfy it:

- **Settle, then admit.** Admit nothing for a batch until every order in it is
  terminal (filled, cancelled, expired or rejected). Then read all their fills,
  sort them by execution time (break ties by venue execution id), and admit
  them in that order. The execution run does this if the orders settle before
  its window closes; otherwise a later run (the 12:00 observation) completes
  it. Until it does, reconciliation must report the batch as pending, not as a
  quantity break.
- **Admit in order, as reported.** Sort each pass's fills across orders, and
  make later passes admit the fills earlier passes did not see. This works only
  if no fill can be reported later than a fill with a later execution time that
  was already admitted. If that cannot be guaranteed, this design is wrong.

Whichever you choose:

1. Never reorder history or backdate. If a fill would still regress, the run
   stops with a clear reason and the book is unchanged.
2. Admission stays idempotent: a fill already admitted is never admitted
   twice. `admit_fill` already reports `written`.
3. While fills are legitimately still arriving, reconciliation must not report
   a quantity mismatch as a break. Report it as pending against the specific
   orders. Once those orders are terminal, a remaining difference is a
   blocking break.
4. Extend the P1-T8 scripted venue with an option to report fills late and
   interleaved across orders, and keep the existing in-order case.

## Where to look

- `src/stock_screener/paper_runtime/submission.py`: `RuntimeSubmissionAuthority`,
  the submission loop (around lines 300–360), `_ingest` (around line 585).
- `src/stock_screener/execution/accounting_adapter.py`: `admit_fill`.
- `src/stock_screener/execution/external/`: `execution_fill_from`, the Alpaca
  adapter's order and fill reads, and how a terminal order status is
  expressed.
- `src/stock_screener/portfolio_accounting/ledger.py`: the time-order rule.
  It is a frozen accounting rule; do not change it.
- `src/stock_screener/execution/external/canary.py`: how the reviewed canary
  polls fills repeatedly and admits them. It is a pattern to learn from, not to
  copy wholesale.
- `src/stock_screener/paper_runtime/environment.py`: `reconcile`, for the
  pending-versus-break distinction.
- `tests/integration/test_p1_t8_end_to_end_cycle.py`: the scripted venue.

## Acceptance criteria

1. **Interleaved partial fills across orders.** Order A's second partial fill
   is timed after order B's fill, and B's after A's first. All are admitted,
   in execution-time order, and the run succeeds.
2. **A fill reported only after the execution run's read.** The order's
   remaining quantity fills and is reported later. That fill is admitted by a
   later run, and the following reconciliation is `RECONCILED`.
3. **Between those two runs,** reconciliation reports the order as pending,
   not as a quantity break. Once every order is terminal, a remaining
   difference is a blocking break.
4. **No fill is admitted twice** across any number of runs.
5. **A fill that would still regress** stops the run with a named reason and
   leaves the book unchanged.
6. **The ledger's time-order rule is unchanged,** and its existing tests pass.
7. **The P1-T8 cycle tests still pass,** and `make check` passes.

## Out of scope

- Cancelling or replacing orders.
- Cash reconciliation.
- Any change to the ledger, the fill-admission rules, or the execution
  journal's contract.

## Stop and report

- `ARCHITECTURE_BLOCKED` if correct admission needs a change to the ledger's
  time-order rule, the coordinator's run states, or the execution journal's
  contract. Describe the options.
- `HUMAN_REQUIRED` if waiting for orders to settle needs a time limit nobody
  has approved, for example how long the execution run may poll.

## Done when

The PR is merged, before P1-T3, so the first execution can book its fills.
