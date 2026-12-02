---
type: reference
title: P2-T4 — Install and rebind
---

# P2-T4 — Install and rebind

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | owner |
| **Depends on** | P1-T4, P2-T3 |

```bash
uv run scripts/verify_operator_runtime.py > before.txt
uv run stock-screener paper-ops deployment-install --from ~/alphatrader-staging/2026-12
uv run stock-screener paper-ops deployment-install --from ~/alphatrader-staging/2026-12 --confirm
uv run scripts/verify_operator_runtime.py > after.txt
```

Send both outputs. The orchestrator checks:

- the binding moved from V1 to V4 directly, with no V2 or V3 in between, and the
  account binding digest carried across unchanged;
- all six artefacts are present;
- nothing else changed.
