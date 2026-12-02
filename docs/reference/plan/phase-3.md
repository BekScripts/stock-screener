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

## P3-T1 — Switch to paper execution and arm (owner)

After a go in P2-T6: set the tick's mode to `EXTERNAL_PAPER` and arm, as the
runbook describes. Send `paper-ops status` and `runtime-status` to the
orchestrator.

**Done when** both show armed, `EXTERNAL_PAPER`, kill state permitting, and the
next slot is the 2026-12-31 decision.

## P3-T2 — Watch the cycle (owner + orchestrator)

After each of the three events, send the tick log and `paper-ops status`.

| After the… | The orchestrator checks |
| --- | --- |
| Decision | It recorded the top-decile selection from that session's snapshot, and submitted nothing |
| Execution | Every order traces to the decision; the fills are booked in the accounting ledger; nothing outside the deployment universe traded |
| First reconciliation | `RECONCILED`, with zero breaks, and the journal comparison clean |

If anything halts, follow the runbook; do not repair by hand. The orchestrator
turns any defect into a Phase 4 task.

**Done when** the reconciliation on 2027-01-05 is clean. That completes roadmap
milestone M1.

## P3-T3 — Monthly performance report (agent, draft)

See [P3-T3](phase-3/P3-T3-monthly-report.md). Built during Phase 2, so the
January review in Phase 4 has it.
