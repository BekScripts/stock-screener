---
type: reference
title: Project state
---

# Project state

One page: what this project is, what works, what does not, and what is next.
Last reviewed **2026-11-29**. The plan is in the [roadmap](roadmap.md); the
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
| Unattended paper trading | **Has never completed one cycle** | The runtime is bound to V1, not armed, and its control state is `KILLED`. Both 20-session trials stopped at 0 of 20. [Paper operations](paper-operations.md) |
| Review of the paper deployment code | 9 findings, 8 fixed, 1 partly fixed | The open part: operations cannot yet compare the broker's orders and fills against its own journal, because nothing durable records them. [Phase log](state/phase-log.md), P2.3.1K |
| Live trading with real money | Absent, not just disabled | No live endpoint, flag or fallback exists, and no configuration can add one. [Things not to change](state/do-not-change.md) |

## What stands between today and the first unattended paper rebalance

In order. Items 1, 4 and 5 change what the system is permitted to do and are
the owner's decisions; the rest is work.

1. **Approve a refreshed broker symbol mapping.** Alpaca stopped returning one
   symbol (`CCO`), so the reviewed mapping no longer reproduces. Issuing a new
   one from changed broker data is an authorisation, so nothing was written.
   The deployment universe built from it has to be re-derived and re-reviewed
   with it.
2. **Add a durable record of submitted orders and fills.** Without it, the
   three-way reconciliation reports `journal_comparison: NOT_AVAILABLE`, so a
   run cannot be confirmed clean.
3. **Write the operator inputs** the runtime refuses to start without: risk
   policy, symbol mapping, deployment universe, deployment capability, strategy
   authorisation and account identity. The approved risk limits already exist
   in `docs/reference/deployment/paper-risk-policy-v2.json`.
4. **Move the real runtime from binding V1 to V4.** The transition code exists
   and has never been run against the real runtime. Run
   `uv run scripts/verify_operator_runtime.py` before and after, and compare.
5. **Arm paper operations** (`stock-screener paper-ops arm`).
6. **Schedule `stock-screener paper-ops run-due`.** No scheduler ships with the
   repository; something outside it has to call the command each session.
7. **Watch one full cycle**: a month-end decision at the close, then execution
   on the next session, then a clean three-way reconciliation.

November's decision (2026-11-30) cannot be met. The first reachable month-end
decision is **2026-12-31**, executing on the next session, **2027-01-04**.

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
- **One block lost.** The validation block trails SPY by about 7 percentage
  points in the quarterly variants.

## What was checked on 2026-11-29

`make check` on a fresh clone of `feat/p2-execution-engine` at `b717210`, plus
the fixes below, with no local data:

| Check | Result |
| --- | --- |
| `ruff check .` and `ruff format --check .` | Pass |
| `mypy` (strict, 539 files) | Passes |
| `mkdocs build --strict` | Passes |
| `pytest` with coverage | **Passes**: 6,970 passed, 0 failed, 86 skipped; coverage 84% against an 80% floor |

**`make check` passes on a clean checkout.** The frontend gate
(`make check-web`) was not run.

**Most of the skipped tests are the research results.** 80 of the 86 check the
frozen R1.2–R1.6 backtest records and databases, which are not in the
repository, so they run only on the machine that holds them. CI does not verify
the backtest numbers on this page. The other six are the two live tests (they
need `--live-paper` or `--live-b2`) and four superseded or operator-blocked
paper tests.

Fixed on 2026-11-29, each with a test that fails without the fix:

- **Staleness was judged against the wall clock** (30 tests). The scan that
  scoring runs on passed no date, so a past date's ranking depended on when it
  was computed, and the fixtures went stale on their own on 2026-11-28.
- **The B2 client read the shared AWS config** (1 test). An `~/.aws/config` on
  the machine merged settings into how evidence is written to B2, and an
  `AWS_PROFILE` naming an absent profile stopped the client being built at all.
- **A sweep test depended on free disk space** (1 test). It now waives the
  100 GiB reserve, which has its own test, so it checks only reconciliation.

P2.3.1L had already fixed the 43 failures caused by files only one machine has.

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
