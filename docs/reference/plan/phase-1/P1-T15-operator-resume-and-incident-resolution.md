---
type: reference
title: P1-T15 — Operator resume and incident resolution
---

# P1-T15 — Operator resume and incident resolution

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T14 |
| **Branch** | `feat/p1-t15-operator-resume` |
| **Size** | Medium |

## Why

Found by the P1-T7 agent (#54) on 2026-12-04, and confirmed by the
orchestrator.

**No command can take the paper runtime out of `KILLED` or `PAUSED`, or
resolve an incident.** The domain pieces exist and are tested:

- `KillSwitchStore.activate` (`paper_operations/kill_switch.py`);
- `KillSwitchStore.require_resume_authorized(reconciled=…, open_blocking_incidents=…)`,
  which refuses without a clean reconciliation, with an open blocking incident,
  or with owned orders unresolved at the venue;
- `IncidentStore.acknowledge` and `IncidentStore.resolve`
  (`paper_operations/incidents.py`).

Only the operational drills call them, in their own directories. The CLI has
`arm`, `disarm`, `pause` and `kill`, but no way back.

The real runtime has no kill-switch record, so `current()` reads it as `KILLED`
with `CONTROL_STATE_UNVERIFIABLE`, as designed: absent control state is not
permission. The coordinator ends every run `KILLED` while the switch is not
`ACTIVE`, in `OBSERVE_ONLY` too, and records a `CRITICAL` incident each time.
So P2-T5 (the observe-only rehearsal) cannot start, and neither can anything
after it.

`state/do-not-change.md` forbids resuming from `KILLED` **by restarting a
process**, and forbids an incident that resolves itself. An explicit,
gated operator command is the designed way back, and it is what is missing.

## What to change

1. **Listing incidents already exists:** `paper-ops show-incidents`. Make sure
   it shows each incident's id (the commands below need it), severity, status,
   reason code, opened time and whether it blocks. Extend it if it does not;
   do not add a second listing command.
2. **`paper-ops incident acknowledge --id <id>`** and **`paper-ops incident
   resolve --id <id> --note "<text>"`** call the existing store methods. The
   note is required and non-blank, and is recorded as the operator's. Nothing
   resolves an incident except this command.
3. **`paper-ops resume`** takes the switch from `KILLED` (or `PAUSED`) to
   `ACTIVE`, only if `require_resume_authorized` passes. It establishes each
   condition from evidence it gathers itself, never from a flag:
   - **`reconciled`:** it composes the runtime and runs one reconciliation now.
     Only the verdict `RECONCILED` counts. `PENDING_SETTLEMENT`, a blocking
     break and an unreadable book do not;
   - **`open_blocking_incidents`:** counted from the incident store;
   - **unresolved remote orders:** as `require_resume_authorized` already
     reads them.

   It reads the venue (the reconciliation) but sends no mutating request, and a
   test pins that. Without `--confirm` it prints what it found and what it
   would do, and changes nothing. With `--confirm` it writes the `ACTIVE` state
   through `activate` (`changed_by` `OPERATOR`, reason `OPERATOR_RESUMED`), then
   reads it back.
4. **The first start is the same command.** A runtime with no kill-switch
   record is resumed exactly like one that was killed. No other path writes a
   first `ACTIVE`.
5. **Resume does not arm.** Arming stays the separate `arm` step, and resume
   says so in its output.
6. **The runbook** (`docs/how-to/operate-paper-trading.md`, from P1-T7)
   replaces its "no command exists, stop and tell the orchestrator" steps with
   these commands, and its completeness test keeps passing.

## Where to look

- `src/stock_screener/paper_operations/kill_switch.py`: `KillSwitchStore`,
  `PaperKillSwitch`, `KillState`, `require_resume_authorized`.
- `src/stock_screener/paper_operations/incidents.py`: `IncidentStore`,
  `IncidentStatus`, and which incidents block.
- `src/stock_screener/paper_operations/drills.py`: how the drills use them.
- `src/stock_screener/cli.py`: `arm`, `disarm`, `pause` and `kill`, for the
  shape of an operator command.
- `src/stock_screener/paper_runtime/environment.py`: `reconcile` and its
  verdicts.
- `docs/reference/state/do-not-change.md`, the kill and incident rules, before
  writing anything.

## Acceptance criteria

1. A runtime with no kill-switch record, a clean reconciliation and no open
   blocking incident is resumed to `ACTIVE` by `paper-ops resume --confirm`,
   and the next `OBSERVE_ONLY` run (when armed) is not `KILLED`. That
   end-to-end test fails on `main`.
2. Resume is refused, with `KILL_RESUME_NOT_AUTHORIZED` naming each reason and
   the switch unchanged, for each of:
   - an open blocking incident;
   - a reconciliation that is `PENDING_SETTLEMENT`, has a blocking break, or
     cannot read the book;
   - an unreachable venue;
   - owned orders unresolved at the venue.
3. Without `--confirm`, nothing on disk changes.
4. Resume sends no mutating request (counted at the transport).
5. `incident resolve` without a note, or with a blank one, is refused. With a
   note, the incident is `RESOLVED`, the note is recorded, and it no longer
   counts as blocking.
6. Nothing in the run path (the coordinator, `run-due`, the tick) calls
   `activate`, `resolve` or `acknowledge`. A guard test pins it.
7. The runbook's completeness test passes, and its restart section uses these
   commands.
8. `make check` passes, on each commit.

## Out of scope

- Cancelling orders on a kill (see P1-T16).
- Any change to the kill-switch states, the transition table, or
  `CRITICAL_AUTO_KILL_REASONS`.

## Stop and report

- `ARCHITECTURE_BLOCKED` if resume needs a change to the kill-switch contract,
  the run-state transition table, or the incident model.
- `HUMAN_REQUIRED` if the real runtime's existing incidents need a decision the
  operator cannot make with these commands.

## Done when

The PR is merged. The owner can take the runtime to `ACTIVE`, through the gate,
before the observe-only rehearsal.
