---
type: reference
title: P2-T2 — Time the daily data run
---

# P2-T2 — Time the daily data run

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | owner + orchestrator |
| **Depends on** | — |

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

## Result, 2026-12-20

It does not fit. The full `run-daily` on 2026-12-14, started at 20:40 New York,
took 5 h 55 min (`real 355m28s`, `user 14m57s`): three months to catch up, and
FMP's daily allowance was exhausted, so every company's FMP profile request was
retried before falling back to EDGAR. On 2026-12-20 each stage was timed on its
own with `FUNDAMENTALS_PROVIDER=edgar`: universe, prices and SPY about 2 min;
`update-fundamentals` 47 min 16 s (`processed=5938 succeeded=52 skipped=5834
failed=52`); `score --dry-run` 41 s. The fundamentals stage asks the SEC about
every company on every run, so it cannot fit in the 30-minute window.
[P2-T9](P2-T9-fit-the-decision-day-refresh.md) moves it to a nightly refresh.

The run saved 5,934 score rows dated 2026-12-15: 1,854 `SCORED`, 2,893
`NOT_ELIGIBLE`, 714 `INSUFFICIENT_DATA`, 473 `UNSUPPORTED_SECTOR`, no `ERROR`.
Against the last reviewed cross-section (2026-08-26), missing-data exclusions
rose by 37 and liquidity exclusions fell, so the FMP outage did not distort the
screen; the larger change is 173 more companies under both the price and the
market-cap minimum.

Two checks are still open: that the day's closing bar is in the data at 16:00
(this run started at 20:40), and the time of `run-daily --skip-fundamentals`
after P2-T9 is installed. Scores are dated by the UTC date, so a run after 19:00
New York is dated the next day; the 16:00 decision slot is not affected.

