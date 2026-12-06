---
type: reference
title: P3-T1 — Switch to paper execution and arm
---

# P3-T1 — Switch to paper execution and arm

| | |
| --- | --- |
| **Phase** | 3 — The first paper cycle |
| **Executor** | owner |
| **Depends on** | P2-T6, P1-T18 |

After a go in P2-T6: set the tick's mode to `EXTERNAL_PAPER` and arm, as the
runbook describes. Send `paper-ops status` and `runtime-status` to the
orchestrator.

**Done when** both show armed, `EXTERNAL_PAPER`, kill state permitting, and the
next slot is the 2026-12-31 decision.
