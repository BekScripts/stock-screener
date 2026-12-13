---
type: reference
title: Phase 1 — Unblock the first cycle
---

# Phase 1 — Unblock the first cycle

Code only; nothing in this phase touches a real account. Every task is
implemented by an agent the owner starts in VS Code, reviewed by the
orchestrator, and merged by the owner, as the [task protocol](../protocol.md)
describes. Target: all merged by **2026-12-11**, so Phase 2 can install and
rehearse before the 2026-12-31 decision.

Why these tasks: running the system on 2026-12-01 found three defects that
would stop the first unattended cycle even with every operator step done (T1,
T2, and the missing install path in T3–T4). Reviewing T1 found a fourth (T8), reviewing T2 found T9, and reviewing T8 found T10.
T5 to T7 are what an operator needs to run the cycle unattended and to verify
it.

## Tasks

In the order they are done; the [plan index](../index.md) has each one's
status.

- [P1-T1 — Reconcile the book to the broker by security, with quantities](P1-T1-reconcile-by-security.md)
- [P1-T2 — Make the required-inputs gate check decision runs](P1-T2-required-inputs-gate.md)
- [P1-T8 — An end-to-end simulated cycle; one accounting version throughout](P1-T8-end-to-end-cycle-test.md)
- [P1-T10 — Admit every fill, in time order, including fills reported late](P1-T10-admit-every-fill-in-order.md) (priority)
- [P1-T9 — `run-due` reports a strategy refusal as a blocked run, with its cause](P1-T9-run-due-refusals.md)
- [P1-T3 — A read-only command that stages a deployment for review](P1-T3-deployment-plan-command.md)
- [P1-T4 — A command that installs a reviewed deployment and rebinds](P1-T4-deployment-install-command.md)
- [P1-T11 — Draft the strategy grant for a staged universe](P1-T11-draft-the-deployment-grant.md)
- [P1-T12 — Pin the risk policy at composition](P1-T12-pin-the-risk-policy.md)
- [P1-T13 — Pace venue requests under the account rate limit](P1-T13-pace-venue-requests.md)
- [P1-T14 — `run-due` finds its slots on the operational calendar](P1-T14-run-due-on-the-operational-calendar.md)
- [P1-T15 — Operator resume and incident resolution](P1-T15-operator-resume-and-incident-resolution.md)
- [P1-T16 — Report every run that did not complete, and say what a kill does](P1-T16-report-every-run-that-did-not-complete.md)
- [P1-T17 — Extend the operational calendar through 2028-03-31](P1-T17-extend-the-operational-calendar.md) (follow-up; must land before 2027-02-15; does not block Phase 2)
- [P1-T18 — Three things the owner must be able to see before arming](P1-T18-pre-arming-visibility-fixes.md) (F-2, F-4, F-7; must land before P3-T1)
- [P1-T5 — Record orders and fills durably; compare the journal](P1-T5-durable-order-record.md)
- [P1-T6 — A scheduler kit for the Linux operations machine](P1-T6-scheduler-kit.md)
- [P1-T7 — The operator runbook](P1-T7-operator-runbook.md)

**Done when** all eighteen are merged and `make check` passes on `main`. All
eighteen are merged (#27 to #61).
