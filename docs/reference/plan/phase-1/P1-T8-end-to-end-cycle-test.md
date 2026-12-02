---
type: reference
title: P1-T8 — An end-to-end simulated cycle, and one accounting version throughout
---

# P1-T8 — An end-to-end simulated cycle, and one accounting version throughout

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T1 |
| **Branch** | `test/p1-t8-end-to-end-cycle` |
| **Size** | Medium |

## Why

Every piece of the monthly cycle has tests, but no test runs the cycle through
the production wiring:

1. a decision at a month-end close;
2. its execution on the next session, with fills;
3. the next session's reconciliation against the broker.

That gap is how P1-T1's defect survived: every reconciliation test had an empty
book, because no test ever produced a filled one through the real path.

The P1-T1 review also found that the ledger is replayed under different
accounting versions on the same path:

- the runtime's submission authority replays with no version
  (`paper_runtime/submission.py` about lines 395 and 556), which means the
  default, V1;
- the execution engine and the accounting adapter replay under V2
  (`execution/engine.py` about line 148, `execution/accounting_adapter.py`
  about line 158);
- the reconciliation, after P1-T1, replays under the binding's
  `accounting_engine_version`.

`state_fingerprint` includes the accounting version, so the same ledger
fingerprints differently under V1 and V2. Anywhere one is compared with the
other, a real execution could refuse itself with `STATE_DRIFT_SINCE_APPROVAL`,
or a drift could go unseen.

## What to change

1. **Write the end-to-end test.** Use the production composition
   (`compose_operations` or the closest seam to it that does not need the
   network), a bootstrapped temporary runtime with all six operator artefacts,
   a stored score cross-section for the decision session, and a fake venue
   transport that accepts orders and reports fills. Drive the real schedule
   through three sessions:
   - month-end decision at 16:00 ET: a decision is recorded and nothing is
     submitted;
   - next session at 09:35 ET: the decision's orders are submitted, the fills
     are admitted, and the book holds them;
   - the session after, at 12:00 ET: the reconciliation is `RECONCILED` with
     the held positions compared, and the observation succeeds.

   Include partial fills on at least one order.
2. **Use one accounting version.** Every replay on the runtime path uses the
   binding's `accounting_engine_version`, and every fingerprint comparison
   compares two states replayed under the same version. Add a test that would
   fail if a replay on the runtime path dropped the version.
3. **Do not fix anything else the test exposes.** If the end-to-end test fails
   for a reason other than the replay version, stop. Commit nothing beyond the
   failing test on your branch, and report the failure with
   `TASK_UNCLEAR: end-to-end defect found` and the exact assertion. The
   orchestrator turns it into its own task.

## Where to look

- `src/stock_screener/paper_runtime/composition.py`: `compose_operations`.
- `src/stock_screener/paper_runtime/submission.py`:
  `RuntimeSubmissionAuthority`, `_open_book`, `_require_no_drift`, `_ingest`.
- `src/stock_screener/paper_runtime/orchestration.py`: `RuntimePlanner`.
- `src/stock_screener/paper_operations/coordinator.py`: `run_due`.
- `src/stock_screener/portfolio_accounting/accounting.py`: `replay` (its
  default is V1), and `anchor.py`, `state_fingerprint`.
- `src/stock_screener/execution/accounting_adapter.py`, `engine.py`.
- Existing integration tests: `test_p2_3_1b_runtime_wiring.py`, the P2.3.1D to
  P2.3.1K test files, and the fakes they use for the venue.

## Acceptance criteria

1. The end-to-end test runs the three sessions through the production wiring
   and passes: decision recorded, orders submitted and filled (including a
   partial fill), the book holding the fills, and the next reconciliation
   `RECONCILED` with `positions_compared` greater than zero.
2. Every ledger replay under `paper_runtime/` passes the binding's accounting
   version, and a test fails if one does not.
3. The test makes no network request, and its venue fake cannot reach a real
   host.
4. `make check` passes.

## Out of scope

- The journal comparison (P1-T5).
- Any defect other than the replay version: report it instead.

## Stop and report

- `TASK_UNCLEAR: end-to-end defect found` as described above.
- `ARCHITECTURE_BLOCKED` if a stored fingerprint was recorded under V1 and
  changing the replay version would make recorded evidence unverifiable.

## Done when

The PR is merged. The monthly cycle has run end to end at least once, in a
test.
