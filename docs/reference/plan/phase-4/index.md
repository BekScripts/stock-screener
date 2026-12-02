---
type: reference
title: Phase 4 — Three clean months
---

# Phase 4 — Three clean months

The January, February and March 2027 cycles run on the paper account with
nobody touching them. This is roadmap milestone M2.

## Each month

1. **The cycle runs.** Decision at the last session's close, execution the next
   morning, reconciliation every session after.
2. **The owner sends the orchestrator** the month's tick logs, `paper-ops status`,
   and the monthly report from [P3-T3](../phase-3/P3-T3-monthly-report.md).
3. **The orchestrator reviews:**
   - every session ran or was refused for a stated reason;
   - no reconciliation break went unexplained;
   - the holdings match the decision;
   - the paper return is set beside SPY's and the backtest's expectation.
4. **Any defect becomes a new task** in this phase, specified and implemented
   the same way as Phase 1 tasks.

## Tasks

| ID | Task | Executor | Depends on |
| --- | --- | --- | --- |
| P4-T1 | January 2027 cycle review | orchestrator | P3-T2 |
| P4-T2 | February 2027 cycle review | orchestrator | P4-T1 |
| P4-T3 | March 2027 cycle review | orchestrator | P4-T2 |

New defect tasks are added here as `P4-T4` onward.

**Done when** three consecutive cycles, and every session between them, finish
with no safety incident and no hand repair.
