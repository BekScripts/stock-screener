---
type: reference
title: P3-T2 — Watch the cycle
---

# P3-T2 — Watch the cycle

| | |
| --- | --- |
| **Phase** | 3 — The first paper cycle |
| **Executor** | owner + orchestrator |
| **Depends on** | P3-T1 |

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
