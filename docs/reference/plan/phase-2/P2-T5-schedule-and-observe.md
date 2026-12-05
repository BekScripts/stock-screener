---
type: reference
title: P2-T5 — Schedule and observe
---

# P2-T5 — Schedule and observe

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | owner + orchestrator |
| **Depends on** | P1-T6, P1-T7, P1-T9, P1-T14, P1-T15, P1-T16, P2-T1, P2-T4 |

1. Install the scheduler kit on the mini PC by following its how-to page (from
   P1-T6), in `OBSERVE_ONLY` mode, and configure the alert command so a
   failure reaches your phone.
2. Bring the runtime out of its current `KILLED / CONTROL_STATE_UNVERIFIABLE`
   state and arm it in `OBSERVE_ONLY` mode, as the runbook (from P1-T7)
   describes. Every run needs an arm for its mode; observe-only runs still
   submit nothing.
3. From 2026-12-14, every trading day, send the orchestrator the tick log, or
   paste `paper-ops status`. The orchestrator checks each session ran clean and
   records it.

**Done when** at least ten consecutive sessions ran clean, with every
incident explained.
