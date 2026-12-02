---
type: reference
title: P2-T3 — Stage, review and approve the deployment
---

# P2-T3 — Stage, review and approve the deployment

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | owner + orchestrator |
| **Depends on** | P1-T3 |

1. Run the P1-T3 command against the paper account (read-only):

   ```bash
   uv run stock-screener paper-ops deployment-plan --out ~/alphatrader-staging/2026-12
   ```

2. Send the orchestrator `REVIEW.md` and `MANIFEST.json`.
3. The orchestrator checks:
   - the diff against the last reviewed artefacts (expected: `CCO` removed,
     little else);
   - the universe size and its exclusions;
   - that the risk policy and strategy authorisation are the reviewed V2 files,
     unchanged.
4. **You approve** the mapping and universe, and confirm the paper risk limits
   in `paper-risk-policy-v2.json` still stand. This is an owner decision; the
   orchestrator cannot make it.

**Done when** you have said "approved" for that staging directory.
