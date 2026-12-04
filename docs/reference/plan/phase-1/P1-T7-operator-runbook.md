---
type: reference
title: P1-T7 — The operator runbook
---

# P1-T7 — The operator runbook

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T4, P1-T6 |
| **Branch** | `docs/p1-t7-operator-runbook` |
| **Size** | Small; documentation only |

## Why

From Phase 2 onward the owner runs the system day to day. The information
needed to do that is spread over `paper-operations.md`, `paper-shadow-soak.md`,
the phase log, the CLI help and the do-not-change list. One page has to answer,
for a non-specialist under time pressure, "what do I do now?"

## What to change

Write `docs/how-to/operate-paper-trading.md`, linked from the docs navigation
and from the project state page. It covers:

1. **The daily check:** the two or three commands to run each trading day,
   what healthy output looks like, and where the tick logs are.
2. **The monthly cycle as a timeline:**
   - the last session's 16:00 decision;
   - the next session's 09:35 execution;
   - the following reconciliation;
   - what each one writes and how to confirm it.
3. **Stopping:** pause, kill and disarm, what each does and does not do, and
   which to use when. State plainly that halting never liquidates.
4. **Every incident and halt reason the runtime can raise**, each with what it
   means and the first thing to do. Generate the list from the code's reason
   codes, not from memory, so none is missing.
5. **Restarting after a halt**, step by step, including the first start: the
   real runtime is `KILLED / CONTROL_STATE_UNVERIFIABLE` today, and every run
   needs an arm for its mode (`OBSERVE_ONLY` or `EXTERNAL_PAPER`).
6. **What never to do:**
   - edit files under `.operations` by hand;
   - place trades manually in the paper account the runtime trades;
   - re-run a decision.
7. **Who decides what:** the owner and orchestrator roles from the
   [task protocol](../protocol.md).
8. **The machine:** it runs on the Linux mini PC (P2-T1) under the `systemd`
   timers from P1-T6. Say how to check the timers and the tick logs, what an
   alert means, and what to do after a power cut or a reboot.
9. **The forward test's manual steps.** The prospective capture commands have
   stages but no clock times (`docs/reference/prospective-capture.md`,
   `prospective-runner.md`), so the tick does not run them. Give the exact
   commands and the order for the **2026-12-31 forward-test decision** and its
   execution packet, and when each must run relative to the 16:00 decision and
   the 09:35 open. Take every time and rule from those docs. If they do not fix
   a time, say so in the runbook and in your report rather than choosing one.
10. **The calendar's end.** The operational calendar ends 2027-03-31, after
    which every tick fails `CALENDAR_EXHAUSTED`. Say so, and what the owner will
    see.

## Where to look

- `docs/reference/paper-operations.md`, `docs/reference/paper-shadow-soak.md`,
  `docs/reference/execution-engine.md`.
- `src/stock_screener/paper_operations/`: `kill_switch.py`, `arming.py`,
  `incidents.py`, `errors.py` (reason codes).
- `src/stock_screener/paper_runtime/errors.py`.
- `docs/reference/state/do-not-change.md`.
- The how-to from P1-T6 and the commands from P1-T3 and P1-T4.

## Acceptance criteria

1. Every reason code that can halt a run or raise an incident appears in the
   runbook with a meaning and a first action. Prove completeness with a test
   that collects the codes from the code and checks each appears on the page.
2. Every command shown exists, with the options shown (checked by the same
   test or a second one, using the CLI's help output).
3. The page builds under `mkdocs build --strict` and is linked from the
   navigation and from the project state page.
4. `make check` passes.

## Out of scope

- Any code change other than the completeness tests.

## Done when

The PR is merged before the owner starts P2-T5.
