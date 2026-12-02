---
type: reference
title: Evidence track
---

# Evidence track — does the strategy actually work?

The engineering phases make the system run. This track decides whether running
it with money is justified. It places no orders and runs alongside everything
else.

The current evidence is encouraging but not proof:

- one backtest over about four years;
- a signal t-statistic of 1.76;
- 66.5% of the profit from five months;
- sector labels from today applied to the past;
- no style benchmark;
- a flat cost model.

See *What the evidence does not show* on the
[project state](../../PROJECT_STATE.md) page.

## E-T1 — Reproduce the frozen backtest (owner + orchestrator)

80 of the 86 skipped tests check the frozen R1.2–R1.6 records, which exist only
on the owner's machine. CI never verifies them.

On that machine, run:

```bash
uv run pytest -q -rs tests/integration/test_r1_*.py
```

Send the summary line and any failures. The orchestrator checks that the
frozen figures on the project state page reproduce. **Done when** they do, or
the differences are explained.

## E-T2 — Style benchmarks (agent, draft)

Compare the monthly top-decile result with portfolios that capture a plain
style tilt over the same universe and dates:

- a growth tilt;
- a 12-1 month price momentum decile;
- the same universe weighted by size.

If the strategy's excess return mostly disappears against one of them, the
"edge" is that style. The orchestrator refines this into a `ready` task after
reading `docs/reference/backtest-harness.md` and the R1 experiment code.

## E-T3 — Sector-label sensitivity (agent, draft)

99% of tradable observations use a sector classification taken from today. Measure how
much the result moves when sector-based exclusions are dropped, or replaced
with labels as of each date where they are available.

## E-T4 — Spread costs (agent, draft)

Replace the flat 10 bps per side with a cost that includes an estimated bid-ask
spread by liquidity bucket, and report how the result changes.

## E-T6 — Backtest the strategy that will actually trade (agent, draft)

The paper account runs `ALPHATRADER_COMPOUNDER_MONTHLY_V2`, not V1. V2 ranks
only the companies in the deployment universe: those the venue trades in
fractional shares, 1,821 in the last reviewed universe. Every recorded backtest
(R1.0–R1.6) ran V1 over all eligible companies. So no evidence yet describes
the strategy the account will hold.

Rerun the R1 monthly baseline with V2's population: the intersection of V1's
eligibility with the deployment universe, then the top decile of that. Report
it beside the V1 result over the same dates.

Known limit, to be stated in the result: the deployment universe is *today's*
venue capability. Applying it to past dates leaves out companies that were
tradable then and are delisted now, which flatters the result. The task should
measure how many past selections that affects.

## E-T5 — The verdict (orchestrator)

After E-T1 to E-T4, E-T6 and three months of paper results (Phase 4), a short
written verdict: the evidence **supports** the strategy, **does not support**
it, or **cannot tell yet**, with the numbers behind it. It is the main input to
the owner's money decision in Phase 5.
