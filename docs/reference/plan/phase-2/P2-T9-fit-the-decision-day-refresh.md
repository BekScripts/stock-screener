---
type: reference
title: P2-T9 — Fit the decision-day refresh inside its window
---

# P2-T9 — Fit the decision-day refresh inside its window

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | agent |
| **Depends on** | P1-T6, P2-T7 |
| **Branch** | `feat/p2-t9-decision-day-refresh` |
| **Size** | Medium |
| **Due** | merged by 2026-12-23, so it is installed before the 2026-12-31 decision |

## Why

The decision slot gives `run-daily` and the decision 30 minutes, and the tick
runs `run-daily` first. P2-T2 timed `run-daily` on the mini PC:

| Run | What | Time |
| --- | --- | --- |
| 2026-12-14, the full `run-daily` | three months to catch up; FMP's daily allowance exhausted, so every company's FMP profile request was retried and fell back to EDGAR | **5 h 55 min** |
| 2026-12-20, each stage on its own, `FUNDAMENTALS_PROVIDER=edgar` | universe, prices and SPY, four sessions to catch up | about 2 min |
| | `update-fundamentals` | **47 min 16 s** (`processed=5938 succeeded=52 skipped=5834 failed=52`) |
| | `score --dry-run` | 41 s |

Even without FMP, the fundamentals stage asks the SEC about every company on
every run, and almost none has anything new. It cannot fit in the window, and it
does not need to: a quarterly filing does not change between the morning and
the close. Everything else fits in a few minutes.

So fundamentals move to a nightly refresh, and the decision slot runs the rest.

## What to change

1. **`run-daily --skip-fundamentals`.** A new option on the existing command.
   Without it, `run-daily` is unchanged. With it, `run-daily` runs every stage
   except the fundamentals refresh, in the same order, and prints one line in
   place of that stage's summary naming that it was skipped and when the stored
   fundamentals were last refreshed (the newest stored fundamentals fetch time,
   read through the existing repositories). If nothing records that time, print
   that it is unknown rather than inventing one. The option changes nothing
   else: the same scoring, the same enrichment, the same ranking output.

2. **The decision slot uses it.** In `scripts/alphatrader_tick.py`, the
   month-end decision slot runs `run-daily --skip-fundamentals` and then
   `paper-ops run-due`, exactly as it runs `run-daily` today. Every rule that
   applies to `RUN_DAILY` today (a failure stops `run-due` and alerts once)
   applies unchanged. No other slot changes.

3. **A nightly fundamentals refresh.** A script,
   `scripts/refresh_fundamentals.py`, and units
   `scripts/systemd/alphatrader-fundamentals.service` and `.timer`, following
   the digest's conventions (P2-T7): project environment through `uv run
   --frozen`, the tick's config file for the alert command, its own dated log
   (`fundamentals-YYYY-MM-DD.log`) beside the tick's, the same placeholders in
   the units, user units, `Persistent=false`. The script:
   - runs `stock-screener update-fundamentals` from the repository root;
   - does **not** take the tick's lock. It runs at 02:15 New York, Monday to
     Friday, hours away from every slot, and must never be able to block a
     tick;
   - is stopped by systemd if it runs past 4 hours (`RuntimeMaxSec=`), so it
     cannot still be writing when the 09:35 slot opens. The kill counts as a
     failure;
   - on a non-zero exit, a timeout or any exception, sends one alert through
     the tick's `alert_command` (reuse the tick's helper, as the digest does)
     and exits non-zero. No alert command configured means log only;
   - logs the stage's summary line and how long it took.

4. **Docs.**
   - The scheduling how-to: the new units, how to install, enable and run them
     by hand, and that `FUNDAMENTALS_PROVIDER=edgar` is the recommended setting
     on the operations machine, because FMP is then spent only by enrichment,
     which stops at the first exhausted-quota response.
   - The operator runbook: the decision-day sequence, what the
     `--skip-fundamentals` line means, and what to do when the nightly refresh
     alerts (start it again by hand before 09:00; if it cannot finish, the
     decision runs on the previous day's fundamentals, which is acceptable for
     one day).
   - `state/regression-requirements.md`: one table for P2-T9.
   - `state/known-limitations.md`: one entry. On a decision day the scores use
     fundamentals refreshed that night, so a filing made during the day is not
     in them until the next month.

## Where to look

- `run_daily_command` in `src/stock_screener/cli.py`, and the stage functions it
  calls.
- `scripts/alphatrader_tick.py`: `RUN_DAILY` and `plan_tick`.
- `scripts/publish_ops_digest.py` and `scripts/systemd/alphatrader-digest.*`
  for the conventions to copy.
- `docs/how-to/schedule-paper-operations.md` and
  `docs/how-to/operate-paper-trading.md`.

## Acceptance criteria

1. `run-daily --skip-fundamentals` calls every stage `run-daily` calls except
   the fundamentals refresh, in the same order, and prints the skipped line
   with the stored refresh time, or "unknown" when none is stored. Test it with
   the mock providers.
2. `run-daily` without the option behaves exactly as before. The existing
   `run-daily` tests pass unchanged.
3. The tick's month-end decision plan is `run-daily --skip-fundamentals`, then
   `run-due`. A failing first command still stops `run-due` and alerts once.
   No other slot's plan changes. Existing tick tests pass, changed only where
   they name the decision command.
4. The refresh script runs `update-fundamentals` once, takes no lock (a held
   tick lock does not delay it), writes its dated log, and on a failed command
   or an exception sends exactly one alert, with the message as a single
   argument and no shell, and exits non-zero.
5. The units parse. The timer fires Monday to Friday at 02:15
   `America/New_York` with `Persistent=false`, and the service sets
   `RuntimeMaxSec=` to 4 hours. No absolute path from your own machine appears.
6. Docs build under `mkdocs build --strict`.
7. `make check` passes, and every commit passes on its own. No test touches the
   network, a real database or the real runtime.

## Out of scope

- Making the fundamentals stage itself faster (skipping unchanged companies,
  parallel requests). Worth doing later; not before 2026-12-31.
- Changing what `update-fundamentals`, scoring or enrichment compute.
- The UTC date a score is stamped with (a run after 19:00 New York is dated the
  next day). The decision slot runs at 16:00 New York, the same UTC date.
- Editing anyone's `.env`. The owner sets `FUNDAMENTALS_PROVIDER` on the
  operations machine.
- Installing anything on the mini PC.

## Stop and report

- If skipping the fundamentals stage would change what scoring reads in any way
  other than leaving the stored fundamentals as they are, report it.
- If the newest fundamentals fetch time cannot be read through the existing
  repositories without a new query layer or a migration, print "unknown" and
  report it rather than adding one.
- If the tick's tests depend on `RUN_DAILY` in a way that would change any
  slot other than the decision slot, report it.

## Done when

The PR is merged. The owner installs it on the mini PC, sets
`FUNDAMENTALS_PROVIDER=edgar`, and times one
`run-daily --skip-fundamentals` by hand after 16:00, which must finish well
inside 30 minutes.
