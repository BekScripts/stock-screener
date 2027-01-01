---
type: reference
title: Project state
---

# Project state

One page: what this project is, what works, what does not, and what is next.
Last reviewed **2026-12-12**. The plan is in the [roadmap](roadmap.md); the
history is in the [phase log](state/phase-log.md).

## What this project is

One repository, two layers:

| Layer | What it does | Status |
| --- | --- | --- |
| **Compounder Radar** | Scans U.S. stocks, scores them, ranks them and writes cited research | Complete and usable |
| **AlphaTrader** | Turns that score into a portfolio and trades it through a broker without a person in the loop | Under construction, paper account only |

The goal is a system that trades by itself. **It does not do that yet.**

## Where things stand

| Area | Status | Detail |
| --- | --- | --- |
| Screener, scoring, AI research, dashboard | Working | [Project brief](project-intro.md), phases 1–7 |
| Point-in-time research dataset | Built and frozen | [Backtest data contract](backtest-contract.md). The databases and the evidence store are **not** in this repository |
| Backtest | Run once per variant, results recorded | Monthly top decile, 2022-02 to 2026-04: +117.7% against SPY +68.2%, +110.9% after a flat 10 bps cost. [Experiments](state/experiments.md) |
| Proof that the strategy has an edge | **Not established** | See *What the evidence does not show* below |
| Forward test (records decisions, places no orders) | 0 valid observations | The 2026-09-30 decision was missed. Next decision: **2026-12-31, 16:00 New York**. [Capture pipeline](prospective-capture.md) |
| Portfolio risk engine, accounting books, execution engine | Built, tested offline | [Risk engine](portfolio-risk-engine.md), [accounting](portfolio-accounting.md), [execution](execution-engine.md) |
| Connection to the Alpaca paper account | Proven once | One authorised order went out and was booked on 2026-10-07. The paper book was opened on 2026-10-10 with $91,636.94 cash and no positions |
| Unattended paper trading | **Has never completed one cycle** | Since 2026-12-21 the runtime is bound to V4 (strategy V2, 1,701-name universe), armed `OBSERVE_ONLY`, `ACTIVE`, with its timers on the mini PC; no observe-only session has run yet. Both 20-session trials stopped at 0 of 20. [Paper operations](paper-operations.md) |
| Review of the paper deployment code | 9 findings, all fixed in code | The last one: reconciliation now compares the broker's orders and fills with the runtime's execution journal (P1-T5). Not yet run against the paper account. [Phase log](state/phase-log.md), P2.3.1K |
| Live trading with real money | Absent, not just disabled | No live endpoint, flag or fallback exists, and no configuration can add one. [Things not to change](state/do-not-change.md) |

## What stands between today and the first unattended paper rebalance

The full list, in order and with owners, is milestone M1 of the
[roadmap](roadmap.md), broken into tasks in Phases 1–3 of the
[plan](plan/index.md). In short:

**Three defects found by running the system on 2026-12-01**, which would stop
the first cycle even with every operator step done (two fixed, one half
done):

1. **The reconciliation cannot match a held position.** It reads the book as
   `ledger.state`, which does not exist, so the book is always empty; and a
   ticker lookup could not match its `("COMPANY", n)` keys anyway. With one
   position held on both sides it reports `BREAKS_BLOCKING`, so the runtime
   would halt itself the morning after its first fill. It also never compares
   quantities. **Fixed 2026-12-02** (P1-T1, PR #27): positions are matched by
   security through the bound mapping and compared exactly, and an unreadable
   book or a missing mapping blocks.
2. **No operator command installs the deployment.** The rebind and the six
   artefact writers are tested but only callable from Python. **Commands
   built, not yet run on the real runtime:** `paper-ops deployment-plan` stages
   a deployment for review without changing anything (P1-T3, PR #39);
   `deployment-grant` drafts the owner's strategy grant for the staged universe
   into the staging directory (P1-T11); `deployment-install` installs it and
   moves the binding from V1 to V4 (P1-T4, PR #42). Running them is Phase 2.
3. **The required-inputs gate passes on an empty list.** Production never gives
   the runtime its score date, so the presence and freshness checks see
   nothing. The strategy's own same-day check still refuses missing scores.
   **Fixed 2026-12-02** (P1-T2, PR #33): a decision now requires its
   session's stored scores.

**The journal comparison is built, not yet run on the real account** (P1-T5):
every order the execution journal holds is compared with the venue's record of
it, and a break or an untrustworthy journal blocks the run. Cash is still not
compared.

**Request pacing is built, not yet run on the real account** (P1-T13, found in
review on 2026-12-03). Alpaca refuses more than 200 requests a minute, and a 429
on an order submission leaves the order unresolved. The first execution sends
about 183 orders at once. Every venue request is now paced under 180 a minute
and the venue's own reported count, and reads back off before a retry. A batch
the execution window cannot send at that pace is refused before any order.

**`run-due` finds its slots on the operational calendar, not yet run on the
real runtime** (P1-T14, found 2026-12-04). It built its schedule over stored
benchmark bars up to today, so the 12:00 observation never opened, the
2027-01-04 execution could not open, and a stored mid-month bar opened a 16:00
decision. `run-due`, `runtime-status` and `runtime-smoke` now read the declared
calendar the scheduler tick reads, and refuse past its last session as
`CALENDAR_EXHAUSTED`. That session is 2028-03-31 since P1-T17, which added a
second calendar version checked against NYSE's published schedule; the next
extension is due before 2028-02-15. The scheduler kit for the mini PC is
built and tested but not installed (P1-T6).

**Found in review on 2026-12-02, both fixed the same day:**

- **Fills.** The runtime read fills once, straight after submitting, and
  admitted them order by order, so late fills were never booked and
  interleaved ones were refused. Now every fill is settled in execution-time
  order, a batch is booked only once all of it is known, and settlement holds
  the run lease (P1-T10, PR #37).
- **Accounting version.** The ledger was replayed under V1 in the submission
  authority and V2 in the execution engine. It now replays under the binding's
  version everywhere, and a test runs a whole cycle through the production
  wiring (P1-T8, PR #35).

A strategy refusal now ends a run as a recorded `BLOCKED` run with one line
naming its cause, rather than a traceback (P1-T9, PR #38).

**Resume and incident resolution are built, not yet run on the real runtime**
(P1-T15; the gap was found writing the runbook, P1-T7, 2026-12-04). The
coordinator ends every run `KILLED` while the switch is not `ACTIVE`, in
`OBSERVE_ONLY` too, and nothing could set it back. Now
`paper-ops incident resolve` settles an incident, with a required note, and
`paper-ops resume` sets the switch to `ACTIVE` through
`require_resume_authorized`. It does so only after a reconciliation it runs
itself returns `RECONCILED`, and only with no blocking incident open. It does
not arm. The real runtime was taken through it on 2026-12-21: no incident was
open, reconciliation returned `RECONCILED`, and it resumed `KILLED -> ACTIVE`. A resolved incident that recurs is now
reopened rather than crashing the run.

**Every run that did not complete now alerts, and a kill says what it does**
(P1-T16, built, not yet run on the real runtime). A run that ends `BLOCKED`,
`KILLED`, `PAUSED` or `MISSED` makes `run-due` exit 1 with one
`BLOCKED: <status>: <reason>` line, so the tick alerts once instead of logging
`ok`. `paper-ops kill` and the docs now say it cancels nothing at the venue,
which is what it does. No cancellation was added. Retrying a blocked slot within
its window is an owner decision (F-14).

**What the owner reads before arming now matches what the runtime does**
(P1-T18, built, not yet run on the real runtime). `runtime-status` and the
install summary list an operator input that is not the bound one as
`REFUSED AT PIN`, not `COMPLETE`. A runtime refusal is recorded as a `BLOCKED`
run with its code; one raised after an order reached the venue ends `FAILED`
with the orders sent, never as a clean block. An order the venue closed in a
state the order lifecycle cannot record opens one blocking incident naming it.
Clearing such an order still needs a lifecycle decision.

The day-to-day procedure, and every reason code with a first action, is in the
[operator runbook](../how-to/operate-paper-trading.md).

**Operations machine:** the Linux mini PC (Ubuntu 26.04 LTS) is set up and
holds the data, moved from the Mac on 2026-12-12 with every file checksummed
(P2-T1). Its `make check` matches CI and the runtime reads identically on
both machines; the score database was migrated to `0031` there.

**A daily digest for review is built, not installed** (P2-T7, PR #63). After
the last slot of each weekday the mini PC can push a read-only, redacted copy of
the day's operations to a private repository, where a scheduled review reads it
without reaching the machine: see
[Publish the daily operations digest](../how-to/publish-the-daily-digest.md).
Installing it and scheduling the review is P2-T8.

**Owner steps:** approve the
refreshed instrument mapping and universe (`CCO` no longer reproduces), confirm
the risk policy, issue a strategy grant for the approved universe (a re-read
universe always needs a new one), then install and rebind, arm and schedule.

November's decision (2026-11-30) was not met, nor was December's. The target
is now the **2027-01-29** decision, executing **2027-02-01**.

**A blocker found in the schedule** (2026-12-31). As scheduled, the month-end
decision cannot succeed: the decision tick scores the session after the 16:00
cutoff, and the strategy correctly refuses any score computed after it
(`STRATEGY_INPUT_AFTER_DECISION_TIME`). The refusal is fail-closed: nothing is
decided or executed. The December decision is skipped by owner decision.
P2-T11 moves scoring before the open on a month's last session and leaves the
admissibility rule unchanged. It is built, not installed: the 08:30 tick scores
from completed sessions' bars only, and the 16:00 tick runs `run-due` alone.
Installing it and enabling its timer are owner steps.

**A blocker found on the operations machine** (P2-T2, 2026-12-20). The
decision slot gives `run-daily` 30 minutes, and on the mini PC it took
5 h 55 min. Timed stage by stage, the SEC fundamentals refresh alone takes
47 minutes, because it asks about every company on every run; everything
else takes about 3. P2-T9 moves fundamentals to a nightly refresh and has the
decision slot run the rest. It is merged (#66) and its nightly timer runs on
the mini PC since 2026-12-21; the decision-time run has not been timed yet.

**Installed and started on 2026-12-21** (P2-T3 to P2-T5). Staging found the
venue listing 263 symbols twice (fixed by P2-T10, #68). The owner approved a
1,701-name universe as of 2026-12-15 and signed its grant; the deployment
moved the binding from V1 to V4 directly; the runtime was armed
`OBSERVE_ONLY`, resumed and its timers enabled. A hand tick that evening found
nothing due and exited 0. Nothing has traded.

## What the evidence does not show

The backtest is encouraging and is not proof. Each point is recorded in more
detail in [known limitations](state/known-limitations.md) and
[experiments](state/experiments.md).

- **Short history.** About four years and 51 monthly decisions, in one market
  regime.
- **Not statistically significant.** Mean monthly rank correlation between
  score and next-month return is +0.025 with t = 1.76; the confidence interval
  includes zero.
- **Concentrated.** The best five months produced 66.5% of the profit and 25
  names produced 56.5%.
- **Survivorship.** Delisted companies are 4.1% of the historical universe and
  1.0% of the tradable set.
- **Sector labels are today's.** 99.0% of tradable observations use a current
  classification applied to the past. Recorded as material and unresolved.
- **No style benchmark.** The comparison is against SPY and an equal-weight
  universe only. Nothing separates the result from a general growth or
  momentum tilt.
- **Simple costs.** A flat 10 bps per side; no spread, market impact or
  capacity.
- **Not the strategy that will trade.** The paper account runs V2, which ranks
  only companies the broker trades in fractional shares. Every backtest ran V1
  over all eligible companies (evidence task E-T6).
- **One block lost.** The validation block trails SPY by about 7 percentage
  points in the quarterly variants.

## What was checked on 2026-12-01

`make check` on a fresh clone of `main` at `7e662b1`, with no local data. **It
passes.**

| Check | Result |
| --- | --- |
| `ruff check .` and `ruff format --check .` | Pass |
| `mypy` (strict, 539 files) | Passes |
| `mkdocs build --strict` | Passes |
| `pytest` with coverage | **Passes**: 6,970 passed, 0 failed, 86 skipped; coverage 84% against an 80% floor |

The frontend gate (`make check-web`) was not run.

Run offline on 2026-12-01, with no broker keys and no research data:

| Run | Result |
| --- | --- |
| `run-daily` on the bundled sample data | Completes; ranks **zero** companies (no SPY series, prices end in 2025) |
| `portfolio evaluate` on the advanced risk fixture | Matches its golden output, apart from the timestamp |
| `execution paper-run` on the clean execution fixture | Matches its golden output exactly; journal verified |
| `strategy evaluate` | Refuses: no benchmark sessions to build a calendar from |
| `paper-ops runtime-status`, `runtime-smoke`, `run-due` | Refuse: `RUNTIME_NOT_BOUND`, as they should without an operator runtime |

**Most of the skipped tests are the research results.** 80 of the 86 check the
frozen R1.2–R1.6 backtest records and databases, which are not in the
repository, so they run only on the machine that holds them. CI does not verify
the backtest numbers on this page. The other six are the two live tests (they
need `--live-paper` or `--live-b2`) and four superseded or operator-blocked
paper tests.

The fixes that made `make check` pass on 2026-11-29 are in the
[phase log](state/phase-log.md).

## Rules that hold until the owner changes them

- **Paper only.** No live host, live key or live mode exists, and none is to be
  added without an explicit decision. The full list is in
  [things not to change](state/do-not-change.md), and it is unchanged.
- **No new contract versions and no new layers** until one unattended paper
  cycle has completed. Fix what blocks the cycle; do not build around it.
- **"Complete" means it ran end to end.** A component is not complete because
  its tests pass. It is complete when a real command, run against the real
  paper account or the real dataset, did the thing.
- **This page stays one page.** New history goes in the
  [phase log](state/phase-log.md); new limits, decisions and experiments go in
  their own pages below.

## Where the detail lives

Until 2026-11-29 this page held all of the following. It was split without
editing any of it.

| Page | Holds |
| --- | --- |
| [Phase log](state/phase-log.md) | The phase-by-phase narrative through 2026-10-28 |
| [Frozen decisions](state/frozen-decisions.md) | Decisions made and why |
| [Known limitations](state/known-limitations.md) | Limits found and accepted |
| [Completed experiments](state/experiments.md) | Every run and measurement, with digests |
| [Regression requirements](state/regression-requirements.md) | The tests that pin each guarantee |
| [Things explicitly not to change](state/do-not-change.md) | Deliberate exclusions, including every live-trading refusal |
| [System reference](state/system-reference.md) | Architecture, score versions, data contracts, migrations |

The phase log uses codes. In plain words:

| Code | Means |
| --- | --- |
| Phases 1–7 | The screener: data, scoring, AI research, dashboard, international coverage |
| 8, 9A–9L | Point-in-time data: what was knowable on a past date, delisted securities, universe history |
| B2 | Moving the SEC evidence store to Backblaze B2 and freezing the research dataset |
| R1 | Strategy research: the backtest, two hypotheses (H1 failed, H2 supported on history), the forward test |
| P1 | Portfolio risk engine and accounting books |
| P2.0–P2.2 | Execution engine and the Alpaca paper connection |
| P2.3 | Paper operations: arming, kill switch, scheduled runs, the real paper runtime |
| P2.4 | The 20-session unattended paper trial ("soak") |
| S1.0 | The strategy itself: monthly, top decile by score, equal weight, long only |
