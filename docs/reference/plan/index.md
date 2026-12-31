---
type: reference
title: Plan
---

# Plan

The [roadmap](../roadmap.md) says where the project is going. This plan splits
it into phases and tasks small enough to do one at a time. How a task is
implemented, reviewed and merged is in the [task protocol](protocol.md).

**Status values:** `ready` (specified, can start), `draft` (the orchestrator
refines it before it starts), `blocked` (waits on a dependency), `in progress`,
`in review`, `approved` (reviewed and recommended; waiting for the owner to
merge), `merged` (or `done` for owner tasks), `owner` (waiting on a decision
from the owner).

**Executor values:** `agent` (implementing agent, reviewed by the orchestrator,
merged by the owner), `owner` (only the owner can do it), `orchestrator`.

## [Phase 1 — Unblock the first cycle](phase-1/index.md)

Code only; nothing touches a real account. Target: all merged by **2026-12-11**.

| ID | Task | Executor | Depends on | Status |
| --- | --- | --- | --- | --- |
| [P1-T1](phase-1/P1-T1-reconcile-by-security.md) | Reconcile the book to the broker by security, with quantities | agent | — | merged (#27) |
| [P1-T2](phase-1/P1-T2-required-inputs-gate.md) | Make the required-inputs gate check decision runs | agent | — | merged (#33) |
| [P1-T3](phase-1/P1-T3-deployment-plan-command.md) | A read-only command that stages a deployment for review | agent | — | merged (#39) |
| [P1-T4](phase-1/P1-T4-deployment-install-command.md) | A command that installs a reviewed deployment and rebinds (revised 2026-12-02: V1 → V4 by `revise_deployment`) | agent | P1-T3 | merged (#42) |
| [P1-T5](phase-1/P1-T5-durable-order-record.md) | Record orders and fills durably; compare the journal | agent | P1-T1 | merged (#47) |
| [P1-T6](phase-1/P1-T6-scheduler-kit.md) | A scheduler kit for the Linux operations machine (revised 2026-12-03) | agent | P1-T2 | merged (#51) |
| [P1-T7](phase-1/P1-T7-operator-runbook.md) | The operator runbook | agent | P1-T4, P1-T6 | merged (#54) |
| [P1-T8](phase-1/P1-T8-end-to-end-cycle-test.md) | An end-to-end simulated cycle; one accounting version throughout | agent | P1-T1 | merged (#35) |
| [P1-T9](phase-1/P1-T9-run-due-refusals.md) | `run-due` reports a strategy refusal as a blocked run, with its cause | agent | P1-T2 | merged (#38) |
| [P1-T10](phase-1/P1-T10-admit-every-fill-in-order.md) | **Admit every fill, in time order, including late ones** (priority) | agent | P1-T8 | merged (#37) |
| [P1-T11](phase-1/P1-T11-draft-the-deployment-grant.md) | Draft the strategy grant for a staged universe | agent | P1-T3 | merged (#44) |
| [P1-T12](phase-1/P1-T12-pin-the-risk-policy.md) | Pin the risk policy at composition | agent | P1-T4 | merged (#46) |
| [P1-T13](phase-1/P1-T13-pace-venue-requests.md) | Pace venue requests under the account rate limit | agent | P1-T5 | merged (#49) |
| [P1-T14](phase-1/P1-T14-run-due-on-the-operational-calendar.md) | `run-due` finds its slots on the operational calendar | agent | P1-T6 | merged (#53) |
| [P1-T15](phase-1/P1-T15-operator-resume-and-incident-resolution.md) | Operator resume and incident resolution (blocks P2-T5) | agent | P1-T14 | merged (#56) |
| [P1-T16](phase-1/P1-T16-report-every-run-that-did-not-complete.md) | Report every run that did not complete; a kill says what it does | agent | P1-T15 | merged (#57) |
| [P1-T17](phase-1/P1-T17-extend-the-operational-calendar.md) | Extend the operational calendar through 2028-03-31 (F-11; before 2027-02-15) | agent | P1-T16 | merged (#59) |
| [P1-T18](phase-1/P1-T18-pre-arming-visibility-fixes.md) | Three things the owner must see before arming (F-2, F-4, F-7; before P3-T1) | agent | P1-T17 | merged (#61) |

### Follow-ups found in review

Small defects found while reviewing PRs. None blocks the first cycle. Each
becomes a task when it is scheduled. F-2, F-4 and F-7 were fixed by P1-T18
(#61), and F-11 by P1-T17 (#59).

| ID | Found in | What |
| --- | --- | --- |
| F-1 | #37 (P1-T10) | The run report's `orders_filled` now counts fills admitted in that run, so a batch that settles in a later run reports 0. Rename it, e.g. `fills_admitted`. |
| F-2 | #37 (P1-T10) | An order the venue reports terminal in a state the lifecycle cannot reach stays outstanding, and every later plan is refused with `FILLS_AWAITING_SETTLEMENT`, with no incident raised. Raise one. |
| F-3 | #37 (P1-T10) | `settle_outstanding_fills` sets `journal` and `clock` on the submission authority when they are `None`; pass them in instead. |
| F-4 | #38 (P1-T9) | A `RuntimeBindingError` from the planner (e.g. `FILLS_AWAITING_SETTLEMENT`) still escapes the coordinator without a `BLOCKED` record in the run journal. |
| F-5 | #39 (P1-T3) | A reviewed artefact that is not valid JSON raises `JSONDecodeError` with a traceback instead of `DEPLOYMENT_STAGING_REFUSED`. |
| F-6 | #38, #39 | Intermediate commits that do not pass `make check` on their own. Ask implementing agents to keep every commit green. |
| F-7 | #46 (P1-T12) | `paper-ops runtime-status` and the install's post-install summary call `operator_input_status` without the binding, so a policy refused at its pin still shows `COMPLETE`. Pass the binding. Fix before arming (P3-T1). |
| F-8 | #46 (P1-T12) | The submission authority records `fingerprint_of(policy.body())`, which leaves out the loss controls. |
| F-9 | #49 (P1-T13) | Admitting each fill replays the whole ledger (200 fills took 97 s in a test), and the replay grows every month. Measure it in P2-T5; fix it before it nears a window. |
| F-10 | #49 (P1-T13) | The window check counts order submissions only, not the reads before them. About a minute of margin at 183 orders; harmless today. |
| F-11 | #51 (P1-T6) | The operational calendar ended 2027-03-31; P1-T17 extends it to 2028-03-31. **The next extension is due before 2028-02-15.** |
| F-12 | #51 (P1-T6) | The forward-test capture commands have no clock times, so the tick cannot run them. P1-T7 now covers the manual steps for 2026-12-31. |
| F-13 | #54 (P1-T7) | Four listed reason codes have no production raiser (`OPERATIONS_RUN_IDENTITY_MISMATCH`, `OPERATIONS_AUTHORITY_EXCEEDED`, `VENUE_FALLBACK_NOT_AUTHORIZED`, `SOAK_ACTIVATION_PRECONDITION_FAILED`). The runbook marks them. |
| F-14 | #54 (P1-T7) | A blocked run is final for its slot (`RUN_ALREADY_COMPLETED`), so a transient block at 16:00 loses that month's decision even with time left in the window. Whether a retry inside the window is allowed is an owner decision. |
| F-15 | #54 (P1-T7) | **Due before 2026-12-31.** The forward-test capture refuses `COMMIT_DRIFT` if HEAD moved since it was armed, while the paper runtime needs current `main`. The orchestrator specifies how both run (likely a separate clone pinned at the armed commit). A second clone at `703cf84` is proposed in [P2-T6](phase-2/P2-T6-go-no-go-2026-12-28.md#f-15-how-the-forward-test-capture-runs-proposed-2026-12-29), for the owner to decide. |
| F-16 | #61 (P1-T18) | A stuck order (`ORDER_STUCK_OUTSTANDING`) cannot be cleared by the operator. Resolving its incident while the order is still stuck reopens it, and every later plan stays refused. That fails closed, but one stuck order stops the strategy until the order lifecycle gains an operator path. It needs a decision about the lifecycle, so it goes to the owner if it ever happens. |
| F-17 | #61 (P1-T18) | An `ExecutionError` raised during the post-batch settlement still escapes without a run record. |
| F-18 | #61 (P1-T18) | A kill between two orders records `orders_submitted` 0. That is the kill path's accounting, which P1-T18 did not touch. |
| F-19 | #63 (P2-T7) | The digest names a security as `COMPANY:<id>` only, because the execution journal deliberately does not restore a ticker. Add a display-only ticker beside the identity through the existing `read_symbol_mapping`, so a person can read the day's decisions and orders. |
| F-20 | #63 (P2-T7) | Two small gaps in the digest. The reconciliation export collects only `OSError`, so a report that is not valid UTF-8 ends the digest unpublished (it still alerts and exits 1) instead of landing in `FAILURES.txt`. And the ledger test passes with the day filter removed, because every ledger record in its fixture is stamped the same day. |
| F-21 | P2-T3 (2026-12-21) | Companies that stopped trading stay active and keep being scored on stale prices: ROKU (last price 2026-11-06), KVUE (2026-10-30), BKH and NWE (2026-11-13) were all `SCORED` on 2026-12-15. Staging leaves them out, because the venue no longer lists them, so trading is safe; scoring or the universe update should drop a company whose prices stopped. |
| F-22 | P2-T2 (2026-12-20) | A score is dated by the UTC date, so a run started after 19:00 New York is dated the next day. The 16:00 decision slot is not affected. |
| F-23 | #66 (P2-T9) | With `--skip-fundamentals`, the printed time is when new fundamentals last arrived, not when the refresh last ran, and on a decision day valuation uses the stored profile market cap from the night's refresh (the previous close). |
| F-24 | P2-T6 (2026-12-29) | `paper-ops status` prints `last clean reconcile : never` on a runtime whose every observation reconciled clean: no production code sets `last_clean_reconciliation`. Set it from the latest `RECONCILED` report, or drop the line. |

## [Phase 2 — Install and rehearse](phase-2/index.md)

The owner runs the Phase 1 tools on the real machine; the orchestrator reviews
every output. Nothing submits an order. Window: **2026-12-11 to 2026-12-30** (the go/no-go moved from 2026-12-28 on
2026-12-20).

| ID | Task | Executor | Depends on | Status |
| --- | --- | --- | --- | --- |
| [P2-T1](phase-2/P2-T1-choose-the-machine.md) | Set up the mini PC (decided 2026-12-03: dedicated Linux mini PC) and move the data | owner | — | done 2026-12-12 |
| [P2-T2](phase-2/P2-T2-time-the-daily-data-run.md) | Time the daily data run on the real universe | owner | — | done 2026-12-20: too slow, see P2-T9 |
| [P2-T3](phase-2/P2-T3-stage-review-and-approve-the-deployment.md) | Stage the deployment, review it, approve it | owner + orchestrator | P1-T3, P1-T11, P2-T1, P2-T10 | done 2026-12-21: 1,701 members, grant signed |
| [P2-T4](phase-2/P2-T4-install-and-rebind.md) | Install the deployment and rebind | owner | P1-T4, P2-T3 | done 2026-12-21: V1 → V4 |
| [P2-T5](phase-2/P2-T5-schedule-and-observe.md) | Install the schedule; observe every session until the go/no-go (about five sessions for 2026-12-31, owner's decision 2026-12-20) | owner + orchestrator | P1-T6, P1-T7, P1-T9, P1-T14, P1-T15, P1-T16, P2-T1, P2-T4 | in progress: armed `OBSERVE_ONLY`, resumed and timers on 2026-12-21 |
| [P2-T6](phase-2/P2-T6-go-no-go-2026-12-28.md) | Go/no-go for the first paper cycle, 2026-12-30 (moved from 2026-12-28) | owner | P2-T5, P2-T9 | owner: go recommended on three conditions (2026-12-29) |
| [P2-T7](phase-2/P2-T7-publish-the-daily-digest.md) | Publish a read-only daily operations digest to a private repository | agent | P1-T6 | merged (#63) |
| [P2-T8](phase-2/P2-T8-install-the-digest-and-schedule-the-review.md) | Install the digest; schedule a weekday Claude review of it (after step 1 of P2-T5, before its practice run) | owner + orchestrator | P2-T1, P2-T7, step 1 of P2-T5 | blocked |
| [P2-T9](phase-2/P2-T9-fit-the-decision-day-refresh.md) | Fit the decision-day refresh inside its 30-minute window: nightly fundamentals, `run-daily --skip-fundamentals` at 16:00 | agent | P1-T6, P2-T7 | merged (#66) |
| [P2-T10](phase-2/P2-T10-resolve-repeated-venue-symbols.md) | Resolve a venue symbol listed twice (263 on 2026-12-21; 23 scored), which stops staging | agent | P1-T3 | merged (#68) |
| [P2-T11](phase-2/P2-T11-score-before-the-decision-cutoff.md) | Score the decision session before its 16:00 cutoff: pre-open scoring on a month's last session, `run-due` alone at 16:00 | agent | P2-T9 | ready |

## [Phase 3 — The first paper cycle](phase-3/index.md)

Decision 2026-12-31 at the close, execution 2027-01-04, first reconciliation
2027-01-05.

| ID | Task | Executor | Depends on | Status |
| --- | --- | --- | --- | --- |
| [P3-T1](phase-3/P3-T1-switch-to-paper-execution-and-arm.md) | Switch to paper execution and arm | owner | P2-T6, P1-T18 | blocked |
| [P3-T2](phase-3/P3-T2-watch-the-cycle.md) | Watch the cycle; review every artefact it writes | owner + orchestrator | P3-T1 | blocked |
| [P3-T3](phase-3/P3-T3-monthly-report.md) | A monthly performance report: paper against SPY and the backtest | agent | P1-T5 | draft |

## [Phase 4 — Three clean months](phase-4/index.md)

January, February and March 2027 decisions. Each month: the orchestrator
reviews the cycle and the monthly report; any defect becomes a new Phase 4 task
in this table. Done when three consecutive cycles and every session between
them finish with no safety incident and no hand repair.

| ID | Task | Executor | Depends on | Status |
| --- | --- | --- | --- | --- |
| P4-T1 | January cycle review | orchestrator | P3-T2 | blocked |
| P4-T2 | February cycle review | orchestrator | P4-T1 | blocked |
| P4-T3 | March cycle review | orchestrator | P4-T2 | blocked |

## [Evidence track — does the strategy actually work?](evidence/index.md)

Runs alongside everything above and places no orders. This, not the
engineering, decides whether real money is ever justified. Details:
[the evidence track page](evidence/index.md).

| ID | Task | Executor | Depends on | Status |
| --- | --- | --- | --- | --- |
| E-T1 | Reproduce the frozen backtest on the owner's machine | owner + orchestrator | — | owner |
| E-T2 | Style benchmarks: growth, momentum, size-weighted | agent | — | draft |
| E-T3 | How much the result depends on today's sector labels | agent | — | draft |
| E-T4 | A cost model with the bid-ask spread | agent | — | draft |
| E-T6 | Backtest V2, the strategy that will actually trade (fractionable universe only) | agent | — | draft |
| E-T5 | The written verdict: supports, does not support, or cannot tell | orchestrator | E-T1–E-T4, E-T6, P4-T3 | blocked |

## Phase 5 — The money decision

The owner's decision, after Phase 4 and the evidence verdict. If yes, a new
phase is planned for a small, capped live account with a hard loss limit; live
trading is refused by construction today, and lifting that is an explicit,
recorded owner decision. Nothing in this plan authorises it.

## Cleanup — any time, never blocks a phase

| ID | Task | Executor | Status |
| --- | --- | --- | --- |
| C-T1 | Make the bundled sample data produce a ranking | agent | draft |
| C-T2 | Push the release tags the phase log cites, or stop citing them | owner | owner |
| C-T3 | Split `src/stock_screener/cli.py` (about 10,000 lines) | agent | draft |
