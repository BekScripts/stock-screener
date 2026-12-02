---
type: reference
title: P2-T2 — Time the daily data run
---

# P2-T2 — Time the daily data run

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | owner + orchestrator |
| **Depends on** | — |

On a weekday, run this after 16:00 ET from the repository and send the output
and the time it took:

```bash
time uv run stock-screener run-daily
```

The orchestrator checks:

- that it finishes well inside 30 minutes;
- that the scores are dated that session;
- that the day's closing bar is in the data it read.

If any of those fails, the decision-day sequence in P1-T6 needs changing
before Phase 3. **Done when** the orchestrator confirms the timing works.
