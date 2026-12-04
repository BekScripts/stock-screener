---
type: reference
title: P2-T3 — Stage, review and approve the deployment
---

# P2-T3 — Stage, review and approve the deployment

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | owner + orchestrator |
| **Depends on** | P1-T3, P1-T11, P2-T1 |

Run every command in this task **on the mini PC**, which holds the runtime and
the score database after P2-T1.


**Decide first which score date to stage from.** `deployment-plan` defaults
`--universe-as-of` to the reviewed universe's own date (2026-08-26). That gives a
like-for-like diff, in which only the venue moved, but a universe built from
August scores omits every company scored since. The orchestrator recommends
staging twice: once with the default, to see what the venue changed, and once
with `--universe-as-of` set to the latest scored session, which is the one to
approve.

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
5. **You issue the grant for that universe** with the P1-T11 command, under
   your name. `REVIEW.md` will have said the reviewed grant does not cover the
   staged universe: that is expected every time, because the universe
   fingerprint includes when the venue was read, and a grant names one exact
   universe. Without the new grant, `deployment-install` refuses.

   ```bash
   uv run stock-screener paper-ops deployment-grant --staging ~/alphatrader-staging/2026-12 --approved-by "Aziz"
   uv run stock-screener paper-ops deployment-grant --staging ~/alphatrader-staging/2026-12 --approved-by "Aziz" --confirm
   ```

   **Before `--confirm`, compare the `manifest :` line the first command prints
   with the manifest digest in the orchestrator's review.** The grant records
   which manifest it was drafted from, but nothing compares that to the one
   that was reviewed. If they differ, the staging directory changed after
   review: stop and stage again.

6. Send the orchestrator the updated `REVIEW.md` and `MANIFEST.json`.

**Done when** you have said "approved" for that staging directory and its grant
is written.
