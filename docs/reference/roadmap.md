---
type: reference
title: Roadmap
---

# Roadmap

The plan from 2026-11-29. Where the project is today is on the
[project state](PROJECT_STATE.md) page; where the idea came from is in the
[original vision](archive/original-vision.md).

## The goal

A system that trades U.S. stocks by itself: it decides what to hold, places the
orders, keeps its own books and stops itself when something is wrong.

Two different things have to become true, and they are tracked separately:

| Question | Track | Today |
| --- | --- | --- |
| Can it operate unattended without making a mess? | Operations | Not yet. No cycle has completed |
| Does the strategy make more than an index fund? | Evidence | Unknown. The backtest is encouraging, not proof |

Engineering can answer the first. Only time and honest measurement can answer
the second, and no amount of engineering substitutes for it.

## Milestones

Each one is finished when its "done when" line is true of a real run, not when
its code is merged.

### M0 — One project, one description

The trading work lives on `feat/p2-execution-engine`, open for review as
PR #17, while `main` still describes a screener.

- Make `make check` pass on a clean checkout (see the project state page for
  what still fails).
- Merge PR #17 into `main`.
- README, project state and this roadmap describe the same project.
- Push the release tags the phase log cites, or stop citing them.

**Done when** `main` is the trading project and its checks pass on a clean
checkout.

### M1 — The first unattended paper rebalance

The strategy is the one already built: once a month, hold the top tenth of
eligible companies by CompounderScore, equally weighted, long only, on the
Alpaca paper account.

- Clear the seven blockers listed under *What stands between today and the first
  unattended paper rebalance* on the [project state](PROJECT_STATE.md) page.
- Rehearse with `stock-screener paper-ops runtime-smoke`, which submits
  nothing, on the sessions before the decision.
- Add nothing else beyond the durable order and fill record those blockers
  name. No new contract versions, no new layers.

**Done when** one month-end decision is recorded at the close, its orders go
out on the next session, the fills are booked and the three-way reconciliation
is clean, with no manual step between arming and the result.

**Target:** the 2026-12-31 decision, executing 2027-01-04.

### M2 — Three clean months on paper

- The monthly cycle completes three times in a row.
- The daily run completes every session in between, which covers the
  20-session unattended trial the phase log calls the soak.
- Paper results are recorded each month beside SPY and beside what the backtest
  would have predicted for the same month.

**Done when** three consecutive monthly cycles and every session between them
finish with no safety incident and no hand repair.

**Target:** the January, February and March 2027 decisions.

### M3 — Find out whether the edge is real

Research only. Runs alongside M1 and M2 and places no orders.

- Compare the backtest against style benchmarks: a growth index, a momentum
  portfolio, and the same universe weighted by size. Today the only comparisons
  are SPY and an equal-weight universe.
- Replace today's sector labels with labels as they were on each past date, or
  measure how much the result depends on them.
- Add a cost model that includes the bid-ask spread.
- Let the forward test accumulate. Its first decision is 2026-12-31 and it
  needs four quarterly transitions after that, so it cannot give a verdict
  before the end of 2027.

**Done when** there is a written verdict that the evidence supports the
strategy, does not support it, or cannot tell, with the numbers behind it.

### M4 — Decision: real money, or not

A decision for the owner, not a build task. It needs M2 finished and the M3
verdict in hand.

If the answer is yes: a small fixed amount, a hard loss limit that stops
trading, and the same kill switch the paper system has. Live trading is
currently refused by construction, so this also needs an explicit, recorded
decision to lift that refusal.

Nothing in this roadmap authorises live trading.

### M5 — Later, one at a time

From the original vision. Each is considered only after the one before it has
earned its place, and none is scheduled:

1. A second strategy, tested the same way as the first.
2. A shorter cadence than monthly.
3. AI agents inside the decision loop, with risk limits they cannot override.
4. A system that proposes its own changes, behind backtest, paper and human
   approval gates.

## Not now

- More strategies, daily trading or AI agents in the trading loop.
- More infrastructure, more contract versions or more certification layers.
- Anything that touches a live account.

## Cleanup that can happen at any point

Small, independent, and none of it blocks a milestone:

- Split `src/stock_screener/cli.py`, which is about 10,000 lines.
- Document where the databases and the evidence store live and how to restore
  them, since neither is in the repository.
- Bring `AGENTS.md` and `docs/explanation/architecture.md` in line with the
  trading layers.
