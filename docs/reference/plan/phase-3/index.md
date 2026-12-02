---
type: reference
title: Phase 3 — The first paper cycle
---

# Phase 3 — The first paper cycle

The first time the system decides and trades by itself, on the paper account.

| When (ET) | What happens | Who acts |
| --- | --- | --- |
| 2026-12-29 or 30 | Mode switched to `EXTERNAL_PAPER`; armed (P3-T1) | Owner |
| 2026-12-31 16:00 | Month-end data refresh, then the decision is recorded | Automatic |
| 2027-01-04 09:35 | The decision's orders are submitted; fills are booked | Automatic |
| 2027-01-05 12:00 | The first reconciliation with real holdings | Automatic |

## Tasks

One file per task, in order:

- [P3-T1 — Switch to paper execution and arm](P3-T1-switch-to-paper-execution-and-arm.md)
- [P3-T2 — Watch the cycle](P3-T2-watch-the-cycle.md)
- [P3-T3 — Monthly performance report](P3-T3-monthly-report.md) — an agent task, built during Phase 2 so
  the January review in Phase 4 has it.
