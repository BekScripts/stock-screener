---
type: reference
title: P1-T5 — Record orders and fills durably; compare the journal
---

# P1-T5 — Record orders and fills durably; compare the journal

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T1 |
| **Branch** | `feat/p1-t5-journal-comparison` |
| **Size** | Medium to large; the one contract addition Phase 1 allows |

## Why

After P1-T1, the runtime reconciliation compares the book with the broker. It
still cannot compare either with what the runtime itself submitted and had
filled. It reports `journal_comparison: NOT_AVAILABLE_REQUIRES_DURABLE_ORDER_RECORD`.

The reviewed three-way comparison exists. `reconcile_external` takes `orders`
(what was submitted) and `local_filled` (filled quantity per local order id).
But the runtime keeps neither in a readable form: the execution journal records
no quantity by design, with a test that enforces it (see P2.3.1K in the phase
log).

What does exist:

- `SubmissionIntentLog` records each order's `order_id`, `client_order_id`,
  `symbol`, `side` and `quantity` before the request, and its resolution after;
- `RuntimeSubmissionAuthority._ingest` books fills into the accounting ledger
  and journals a fingerprint of each.

So most of the record exists; what is missing is a durable, readable link from
each submitted order to its filled quantity, and the wiring into `reconcile`.

## What to change

1. **Find the smallest durable source of truth** for "order X was submitted for
   Q shares and N shares of it are filled". Prefer reading what is already
   recorded (intent log plus resolution, ledger fill events if they carry the
   order id) over adding storage. Add a new append-only record only if the
   existing ones cannot answer it. If you add one:
   - version it, for example `RUNTIME_ORDER_RECORD_V1`;
   - write it under the runtime root;
   - make it append-only with a verifiable chain, like the other runtime
     stores;
   - document it in `docs/reference/paper-operations.md`.
2. **Wire it into `reconcile`.** Build `orders` and `local_filled` for the
   runtime's epoch and run the reviewed `reconcile_external` comparison.
   Report its verdict in place of `NOT_AVAILABLE`, and make any blocking break
   it finds block `may_execute`.
3. **Fail closed.** A record that is missing, unreadable or fails its chain
   check is a blocking break, never "no orders".
4. **Cash stays reported, not blocking, unless it already blocks.** Do not
   choose a cash tolerance. `reconcile_external` defaults to zero, and changing
   that is an owner decision.

## Where to look

- `src/stock_screener/paper_runtime/environment.py`: `reconcile`, and the
  `journal_comparison` field.
- `src/stock_screener/paper_runtime/submission.py`:
  `RuntimeSubmissionAuthority`, `_ingest` (about line 585),
  `_record_fill_ingested` (about line 946).
- `src/stock_screener/execution/external/submission.py`:
  `SubmissionIntentLog`, `SubmissionIntent` (about lines 145–300).
- `src/stock_screener/execution/external/reconciliation.py`:
  `reconcile_external` and its helpers.
- `src/stock_screener/portfolio_accounting/`: the fill events in the ledger.
- `docs/reference/state/phase-log.md`: P2.3.1K (why the comparison is
  `NOT_AVAILABLE`) and the execution-journal entries.
- `docs/reference/state/do-not-change.md`: the journal's no-quantity rule.

## Acceptance criteria

1. After a simulated execution with fills, `reconcile` reports a journal
   comparison verdict, not `NOT_AVAILABLE`, and a clean run is `RECONCILED`.
2. An order the broker reports filled for more than the local record is a
   blocking break.
3. A local order the broker does not know is a blocking break.
4. A missing or tampered order record is a blocking break.
5. Partial fills across two sessions reconcile correctly.
6. The execution journal still records no quantity of its own, and its
   existing test still passes.
7. Any new record has a version name, a chain check and documentation.
8. `make check` passes.

## Out of scope

- A cash tolerance.
- Any change to what `reconcile_external` decides.
- Repairing breaks. The runtime reports and blocks; it never repairs.

## Stop and report

- `ARCHITECTURE_BLOCKED` if the only correct design changes the execution
  journal's contract or a frozen accounting rule.
- `HUMAN_REQUIRED` if blocking on cash appears necessary to pass a criterion.

## Done when

The PR is merged and the project state page no longer lists the journal
comparison as a gap.
