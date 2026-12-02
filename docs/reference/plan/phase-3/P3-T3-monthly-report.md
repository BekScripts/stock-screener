---
type: reference
title: P3-T3 — Monthly performance report (draft)
---

# P3-T3 — Monthly performance report

| | |
| --- | --- |
| **Phase** | 3 — The first paper cycle |
| **Executor** | agent |
| **Depends on** | P1-T5 |
| **Branch** | `feat/p3-t3-monthly-report` |
| **Status** | **draft**: the orchestrator refines it before it starts |

## Why

Phase 4 asks one question each month: is the paper account doing what the
research said it would? Answering it needs a report that puts three numbers
side by side for the same period:

- the paper account's return, from the accounting book;
- SPY's return, from the stored benchmark series;
- what the backtest convention would have predicted for that month.

The report must not compute any of these from the broker's own figures: the
book is the accounting authority.

## Outline of what to change

- A read-only command, `stock-screener paper-ops monthly-report --month YYYY-MM`,
  that writes a Markdown and a JSON report to a directory the operator names.
- Contents:
  - opening and closing NAV, from the ledger;
  - time-weighted return over the month;
  - SPY's return over the same sessions;
  - holdings and their weights at month end;
  - turnover;
  - fees;
  - any reconciliation breaks or incidents in the month.
- The backtest comparison, if a reviewed way exists to evaluate the strategy
  convention for one month; otherwise state that it is unavailable.

## Open questions for the orchestrator before this is `ready`

- Whether the accounting package already provides NAV and returns, or only
  cash and positions plus marks.
- Which stored prices mark positions at month end.
- Whether the backtest harness can evaluate a single live month without its
  frozen research database.

## Done when

The PR is merged, and the January 2027 review in P4-T1 uses the report.
