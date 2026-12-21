---
type: reference
title: Roadmap
---

# Roadmap

The plan from 2026-11-29, revised 2026-12-01 after running the system and
tracing the path to the first trade in code. Where the project is today is on the
[project state](PROJECT_STATE.md) page; where the idea came from is in the
[original vision](archive/original-vision.md). The work is split into phases and
tasks, with their status, in the [plan](plan/index.md).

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

### M0 — One project, one description ✅

Done 2026-12-01. PR #17 merged the trading work into `main`, `make check` passes
on a clean checkout, and the README, project state and this roadmap describe the
same project. One leftover: the phase log cites release tags that were never
pushed (`pit-research-dataset-v2`, `h2-prospective-capture-v2-armed`). Push them
from the machine that made them, or stop citing them.

### M1 — The first unattended paper rebalance

The strategy is the one already built: once a month, hold the top tenth of
eligible companies by CompounderScore, equally weighted, long only, on the
Alpaca paper account.

**Done when** one month-end decision is recorded at the close, its orders go
out on the next session, the fills are booked, and the next morning's
reconciliation is clean, with no manual step between arming and the result.

**Target:** the 2026-12-31 decision, executing Monday 2027-01-04. If the
go/no-go on 2026-12-30 says no, the 2027-01-29 decision, executing 2027-02-01.

Running the system on 2026-12-01 found three defects that would stop this
milestone even with every operator step done. They come first.

#### M1.A — Code that has to change (about two weeks)

1. **Reconcile the book to the broker by security, and compare quantities.**
   `AlphaTraderPaperOperationsEnvironment.reconcile` looks up each broker
   position's ticker among the book's position keys, which are `("COMPANY", n)`
   tuples. They can never match. So the morning after the first fill, every
   holding is reported as unexplained, the verdict is `BREAKS_BLOCKING`, and the
   runtime halts itself. It also never compares quantities, only presence.
   Reproduced with one held position on 2026-12-01; no existing test has a
   non-empty book. Fix it through the bound symbol mapping and compare shares
   per security.
2. **Give operators a way to install the deployment.** The instrument mapping
   builder, the six artefact writers and `rebind_runtime` exist and are
   tested, but no CLI command or script calls them. Today the V1→V4 rebind can
   only be done from a Python session. Add one `paper-ops` command that builds
   the mapping from the venue read-only, shows what would change, and writes
   and rebinds only with `--confirm`.
3. **Make the required-inputs gate check something.** Production never passes
   the score date or a freshness window into the runtime environment, so
   `REQUIRED_INPUTS_PRESENT` and `REQUIRED_INPUTS_FRESH` pass on an empty list.
   The strategy still refuses a session with no scores of its own, so this is
   a missing second check rather than an open hole, but the gate should not
   report a pass for evidence it never saw.
4. **Record orders and fills durably**, so the reconciliation can compare the
   journal as well as the book and the broker. Today it reports
   `journal_comparison: NOT_AVAILABLE`. It does not block a run. It is the one
   contract addition M1 allows; nothing else gets a new version until the
   first cycle completes.

#### M1.B — Owner decisions

1. **Where the runtime runs.** The decision window is 16:00–16:30 ET on the
   last session of the month and the execution window 09:35–10:00 ET on the
   next. A late run is refused, which is safe but means a missed month. The
   machine holding the databases, `.evidence` and `.operations` must be awake
   and online at both times. **Decided 2026-12-03:** a dedicated mini PC
   running Linux, scheduled with `systemd` timers in New York time (P2-T1,
   P1-T6).
2. **Approve the refreshed instrument mapping** and the deployment universe
   re-derived from it. M1.A.2 produces them; `CCO` dropping out is why the
   reviewed one no longer reproduces.
3. **Confirm the paper risk policy V2 and the strategy authorisation still
   stand**, or change them.
4. **Rebind, arm and start the schedule**, using the command from M1.A.2.

#### M1.C — Rehearsal

1. **Time the daily data run on the real universe.** The decision reads only
   that session's score snapshot, so `run-daily` must have finished for the
   session before 16:30 ET. Measure how long it takes, and check whether the
   day's close is in the bars it reads by then.
2. **Run the scheduled observation every session from 2026-12-14.** It submits
   nothing; each run must finish clean. Add `paper-ops runtime-smoke` on the
   same days.
3. **Go/no-go on Wednesday 2026-12-30**, moved from 2026-12-28 on 2026-12-20.
   The owner accepted about five clean sessions instead of ten for this
   decision, because the decision-day refresh has to be rebuilt first (P2-T9).
4. The forward test's first decision is also 2026-12-31 at the close, so it
   rides on the same schedule and the same machine.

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
- Reproduce the frozen backtest on the machine that holds its data. 80 of the
  86 skipped tests check those records, and CI cannot run them, so nothing
  outside that machine verifies the published figures.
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
- Make the bundled sample data produce a ranking. `fixtures/sample_universe.json`
  has no SPY series and its prices end in 2025, so `run-daily` on a fresh
  install ranks zero companies.
