---
type: reference
title: Phase 2 — Install and rehearse
---

# Phase 2 — Install and rehearse

The owner runs the Phase 1 tools on the real machine; the orchestrator reviews
every output before the next step. **Nothing in this phase submits an order.**
Window: 2026-12-11 to 2026-12-28.

To hand an output to the orchestrator, paste it into the conversation or
attach the file. The orchestrator replies with go, or with what to fix.

## P2-T1 — Choose the machine (owner)

The machine must be awake and online at 09:35 and 16:00 ET on every trading
day, and holds the research databases, `.evidence` and `.operations`.

| Option | Good | Costs |
| --- | --- | --- |
| **Your Mac**, plugged in, with a scheduled wake (`pmset`) | Data is already there; nothing to move | A closed lid, a dead battery or travel misses a window. A missed decision costs a month; it never causes a wrong trade |
| **An always-on machine** (a Mac mini, or a small cloud server) | Does not depend on your laptop | Copy the data and keys there and keep them in sync; more setup |

Recommendation: your Mac for Phases 2–4, and reconsider before real money.
**Done when** you have told the orchestrator which one.

## P2-T2 — Time the daily data run (owner, reviewed)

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

## P2-T3 — Stage, review and approve the deployment (owner + orchestrator)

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

## P2-T4 — Install and rebind (owner)

```bash
uv run scripts/verify_operator_runtime.py > before.txt
uv run stock-screener paper-ops deployment-install --from ~/alphatrader-staging/2026-12
uv run stock-screener paper-ops deployment-install --from ~/alphatrader-staging/2026-12 --confirm
uv run scripts/verify_operator_runtime.py > after.txt
```

Send both outputs. The orchestrator checks:

- the binding moved from V1 to V4;
- all six artefacts are present;
- nothing else changed.

## P2-T5 — Schedule and observe (owner + orchestrator)

1. Install the scheduler kit by following its how-to page (from P1-T6), in
   `OBSERVE_ONLY` mode.
2. Bring the runtime out of its current `KILLED / CONTROL_STATE_UNVERIFIABLE`
   state and arm it in `OBSERVE_ONLY` mode, as the runbook (from P1-T7)
   describes. Every run needs an arm for its mode; observe-only runs still
   submit nothing.
3. From 2026-12-14, every trading day, send the orchestrator the tick log, or
   paste `paper-ops status`. The orchestrator checks each session ran clean and
   records it.

**Done when** at least ten consecutive sessions ran clean, with every
incident explained.

## P2-T6 — Go/no-go, 2026-12-28 (owner)

The orchestrator recommends go or no-go with the evidence: the clean sessions,
the timing from P2-T2, and any open incident. **You decide.**

- **Go:** Phase 3 for the 2026-12-31 decision.
- **No-go:** keep observing; the next decision is 2027-01-29, executing
  2027-02-01.
