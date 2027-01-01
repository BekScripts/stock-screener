---
type: how-to
title: Operate paper trading day to day
---

# Operate paper trading day to day

This page tells the owner what to do with the paper-trading runtime on the
operations machine: what to check each day, what happens each month, how to stop
it, and what every refusal means. Every command runs from the repository clone
on that machine, as the account that owns it.

Each reason code, time and command here is taken from the code or from the
pages it links to. Where the code has no command for a step, this page says so
rather than inventing one.

!!! danger "Four things to know before anything else (as of 2026-12-05)"

    1. **Only `paper-ops resume` takes the runtime out of `KILLED` or `PAUSED`,
       and only through its gate.** It needs a clean reconciliation, run at the
       moment you resume, and no open blocking incident. Incidents are resolved
       one by one with `paper-ops incident resolve`. Nothing resumes or resolves
       on its own. The real runtime is `KILLED / CONTROL_STATE_UNVERIFIABLE`
       today, and until it is resumed every run ends `KILLED` in either mode.
       See [Restarting](#4-restarting-after-a-halt).
    2. **Every run that did not complete alerts you.** A run that ends
       `BLOCKED`, `KILLED`, `PAUSED` or `MISSED` makes `run-due` exit 1 with one
       `BLOCKED: <status>: <reason>` line, and the tick sends one alert. A tick
       that exits 0 ran nothing, or ran every step to a `COMPLETED_*` status.
    3. **`paper-ops kill` cancels nothing at the venue.** It stops every later
       run and order, and says so. An order already sent stays at the venue
       until it fills or expires at that day's close. If one needs cancelling
       sooner, cancel it in the broker's own dashboard.
    4. **A blocked or killed run is final for its slot.** Running `run-due`
       again in the same window does not retry it; it reports
       `RUN_ALREADY_COMPLETED`. A decision that is blocked at 16:00 is lost for
       that month.

## 1. The daily check

Do this once each trading day, after the 12:00 tick (or after 16:30 on the last
session of a month).

```bash
journalctl -u alphatrader-tick.service --since today --no-pager
uv run stock-screener paper-ops status
uv run stock-screener paper-ops show-incidents
```

**The tick log.** Each tick writes to the journal and to one file per New York
day, `~/.local/state/alphatrader/tick/tick-YYYY-MM-DD.log`. A healthy day has:

- a `tick start` and `tick end, exit 0` pair for each timer that fired;
- `nothing due: ...` for ticks with no open slot;
- for a tick that ran a slot, `run: stock-screener paper-ops run-due ...`, then
  the run's own lines prefixed `  |`, then `ok: <purpose> for <session>`.

**Check the `status` line inside the run's output.** It must be one of these:

| `status` | Healthy when |
| --- | --- |
| `COMPLETED_OBSERVE_ONLY` | any run in `OBSERVE_ONLY` |
| `COMPLETED_NO_ACTION` | an observation or decision in `EXTERNAL_PAPER` |
| `COMPLETED_PAPER_EXECUTION` | the execution session in `EXTERNAL_PAPER` |
| `BLOCKED`, `KILLED`, `MISSED`, `FAILED` | never. Look the cause up in [Reason codes](#reason-codes) |

**`paper-ops status`** reads only local files: no network, no credential. On a
healthy day:

- `kill state` is `ACTIVE`;
- `armed` is `True` and `mode` is the mode you armed;
- `open incidents` is `0`;
- `last successful run` is the run you just read in the log.

**`paper-ops show-incidents`** prints `no incidents open` on a healthy day.
Anything else is an incident; look up its code in [Reason codes](#reason-codes).

Once a week, or after any surprise, also run:

```bash
uv run stock-screener paper-ops runtime-status
uv run stock-screener paper-ops verify-journal
```

`runtime-status` shows the binding, the last decision and any pending execution,
missed slots, the next slots on the operational calendar, and whether the
operator inputs are `COMPLETE`. Anything else is a reason not to arm:
`MISSING [...]` names a file that is absent, and `REFUSED AT PIN [...]` a file
that is present but is not the one the binding names, which composition
refuses with `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH`. `verify-journal` must end with
`chain_verified` and `anchor_verified` both `True`.

## 2. The monthly cycle

The strategy decides once a month and trades the next session. Times are New
York time; slots and windows come from the schedule `run-due` uses
(`paper_operations/strategy_schedule.py`).

| When | Tick runs | Window | What it writes | How to confirm |
| --- | --- | --- | --- | --- |
| Last session of the month, 08:30 | `run-daily --skip-fundamentals --bars-before-score-date` (`PRE_DECISION_SCORE`, a step of the tick, not a runtime slot) | may start until 09:25 | the session's scores | the tick log shows `ok: PRE_DECISION_SCORE for <date>` and `tick end, exit 0` |
| Last session of the month, 16:00 | `paper-ops run-due` (`STRATEGY_DECISION`) | 30 minutes | one frozen decision under `.operations/runtime/decisions/`; run-journal entries; a reconciliation report under `.operations/runtime/reconciliations/` | the log shows `slot : STRATEGY_DECISION for <date>` with a `COMPLETED_*` status; `runtime-status` shows `last decision : <date> … (DECIDED)` and the pending execution session |
| Next session, 09:35 | `paper-ops run-due` (`STRATEGY_EXECUTION`) | 25 minutes | in `EXTERNAL_PAPER`, the orders sent, in the execution journal (`.operations/runtime/execution/`) and the request audit (`.operations/request_audit/`) | `status : COMPLETED_PAPER_EXECUTION` and `mutations` above 0; `runtime-status` shows `last decision : … (EXECUTION_SUBMITTED)`, or `(EXECUTION_COMPLETED)` if every order had already finished |
| Every session that is not a month end, 12:00, including the execution session | `paper-ops run-due` (`SESSION_OBSERVATION`) | 120 minutes | a finished batch's fills, admitted to the accounting ledger (`.operations/runtime/portfolio/`); a reconciliation report | `status : COMPLETED_*`; `paper-ops status` shows `open incidents : 0`; once the batch is booked, `runtime-status` shows `(EXECUTION_COMPLETED)` and no pending execution |

For the first cycle: scoring at 08:30 and the decision at 16:00 on
**2027-01-29**, execution **2027-02-01** at 09:35, then observations at 12:00 on
2027-02-01 and every session after. (The December 2026 decision was skipped by
owner decision and is not made up.) There is no 12:00 observation on a month's last session.

Points to know:

- **Fills are booked once the whole batch has finished.** Every run first books
  a batch whose orders have all finished at the venue (filled, cancelled,
  expired or rejected), and none of it before then. A market order still working
  at 12:00 keeps the batch open until it expires at that day's close, so the
  book may change only at the next session's 12:00 observation. While a batch is
  open, a reconciliation verdict of `PENDING_SETTLEMENT` is not a break.
- **Decision day runs on the night's fundamentals and the previous session's
  closing prices.** In order:
  1. 02:15: the nightly refresh (`alphatrader-fundamentals.service`) runs
     `update-fundamentals` and logs to `fundamentals-YYYY-MM-DD.log`. It
     finishes by 06:15 at the latest.
  2. 08:30: the tick runs `run-daily --skip-fundamentals --bars-before-score-date`:
     universe, prices, the benchmark and scoring. It skips the fundamentals
     refresh and vendor enrichment. If it fails, the tick alerts once.
  3. 16:00: the tick runs `paper-ops run-due`, which takes the decision from the
     scores stored at 08:30. It scores nothing itself.

  In the tick log, `run-daily` prints two lines before it scores and one after:

  ```text
  fundamentals: skipped (--skip-fundamentals); newest stored fetched 2027-01-28T07:41:09+00:00
  price bars: only those before 2027-01-29; newest company 2027-01-28, newest benchmark SPY 2027-01-28
  enrichment: skipped (--bars-before-score-date)
  ```

  Both newest bars should be the previous session's. No bar dated the decision
  session is fetched, stored or scored, even if the vendor already holds one.
  Enrichment is skipped whatever provider is configured, because a vendor's
  market cap carries no date and could reflect that morning's price.

  The fundamentals time, in UTC, is when the newest stored quarter was first fetched. It
  moves only when a refresh finds a new filing, so on a quiet night it can be
  days old even though the refresh ran. Whether the night's refresh ran is in
  `fundamentals-YYYY-MM-DD.log`, which ends with
  `fundamentals refresh end, exit 0`. `unknown` means no stored quarter records
  a fetch time; on the operations machine that would be a fault worth
  escalating.
- **When the nightly refresh alerts** (`AlphaTrader fundamentals <date>:
  FAILED: ...`): read `fundamentals-YYYY-MM-DD.log`, fix the named cause, and
  start the refresh again by hand. It takes most of an hour, so on a decision
  day start it **before 07:30**, to be done before the 08:30 scoring; on any
  other day, before 09:00:

  ```bash
  sudo systemctl start alphatrader-fundamentals.service
  ```

  If it cannot finish, do nothing more. The decision then runs on the previous
  day's fundamentals, which is acceptable for one day. Tell the orchestrator.
  Never start a refresh later than that on a decision day: it takes no lock and
  would still be writing while the session is scored, and nothing it stores
  after the scoring reaches the decision.
- **When the 08:30 scoring alerts** (`FAILED: run-daily exited ... on the
  PRE_DECISION_SCORE step`): read the tick log and fix the named cause. It may
  be run again by hand **before 09:25 only**, with exactly this command:

  ```bash
  cd ~/alpha-trader    # your clone
  uv run --frozen stock-screener run-daily --skip-fundamentals --bars-before-score-date
  ```

  **Never score by hand between 09:25 and the end of the 16:00 decision run** on
  a decision session: no `run-daily`, no `score`, no `enrich` and no pipeline job
  from the dashboard. Scoring again re-stamps every row it writes with the time
  it ran. Rows stamped after 16:00 make the decision refuse with
  `STRATEGY_INPUT_AFTER_DECISION_TIME`, and rows scored after the open can rest
  on that day's unfinished prices. If the scoring cannot be repaired by 09:25,
  leave it: the decision blocks, nothing is traded, and the month is missed.
- **The decision needs that session's scores.** The 08:30 step stores them. An
  earlier session's scores are never used instead. If they are missing, the decision is refused with
  `REQUIRED_OPERATIONAL_INPUT_MISSING` (in `EXTERNAL_PAPER`) or
  `STRATEGY_INPUT_INCOMPLETE` (in `OBSERVE_ONLY`). A refused decision is not
  retried.
- **In `OBSERVE_ONLY` the execution slot is refused by design** with
  `OPERATIONS_MODE_FORBIDS_MUTATION`, and the tick exits 2 with an alert. That
  is expected: observe-only never sends an order.
- **A missed slot is never run late.** If the execution window closes without
  executing, the next `run-due` records `MISSED_STRATEGY_EXECUTION` and the
  decision becomes `EXECUTION_MISSED` for good.

## 3. Stopping

| Action | Command | Blocks new orders | Cancels orders at the venue | Sells positions | Can be undone with a command |
| --- | --- | --- | --- | --- | --- |
| Disarm | `paper-ops disarm --reason "..."` | yes, from the next run | no | **no** | yes: `paper-ops arm` |
| Pause | `paper-ops pause --reason "..."` | yes, immediately, before every order | no | **no** | yes: `paper-ops resume` (see below) |
| Kill | `paper-ops kill --confirm --reason "..."` | yes, immediately, before every order | **no** (see below) | **no** | yes: `paper-ops resume`, only through its gate |
| Turn the timers off | `sudo systemctl disable --now ...` (see [the scheduling how-to](schedule-paper-operations.md#8-turn-the-schedule-off)) | no tick starts | no | **no** | yes: `enable --now` |

```bash
uv run stock-screener paper-ops disarm --reason "why, for the record"
uv run stock-screener paper-ops pause --reason "why, for the record"
uv run stock-screener paper-ops kill --confirm --reason "why, for the record"
```

**Halting never liquidates.** None of these sells or closes a position. A filled
position is an accounting fact created by an authorised decision, and only
another authorised decision may unwind it.

**Which to use:**

- **To stop scheduled runs for a while** (going away, changing the machine),
  disarm, and turn the timers off. Both are undone with a command.
- **When something looks wrong** and you want no new order sent until it is
  understood, kill. The kill switch is re-read before every single order, so it
  takes effect in the middle of a run. Leaving a kill needs `paper-ops resume`,
  which refuses until the venue reconciles cleanly with the book and no blocking
  incident is open.
- **Pause** blocks new orders the same way, and neither a pause nor a kill
  cancels anything. The differences are what is recorded and how it is left.
  `resume` leaves a pause without the reconciliation and incident conditions a
  kill needs. It still shows them, and an open blocking incident still blocks
  every run.

**What a kill does not do.** `kill` writes `KILLED` locally and verifies it,
and contacts no venue, so a broker outage cannot prevent it. It cancels nothing
at the venue, and its output says so. An order sent in the 09:35 execution is a
DAY order and expires at that day's close if it has not filled. If one needs
cancelling sooner, cancel it in the broker's own dashboard and tell the
orchestrator. The next run settles it as cancelled, like any order that ended at
the venue.

## 4. Restarting after a halt

### What leaves each halt

| Halt | Leave it with | What it needs |
| --- | --- | --- |
| Not armed, disarmed, or the grant expired | `paper-ops arm` for the mode | your decision to arm |
| An open `BLOCKING` or `CRITICAL` incident | `paper-ops incident resolve --id <id> --note "..."` | the cause understood and dealt with; the note says how |
| `KILLED`, `KILLED_WITH_UNRESOLVED_REMOTE_ORDER`, or no kill-switch record at all | `paper-ops resume --confirm` | a clean reconciliation run at that moment, no open blocking incident, and no owned order unresolved at the venue |
| `PAUSED` | `paper-ops resume --confirm` | nothing more from the gate; open blocking incidents still block every run |
| A blocked or missed run | nothing: it stays as recorded, and the next slot runs on its own | — |

**How `resume` decides.** It checks, now, that:

- the records on disk are the runtime's bound ledgers and both verify;
- the paper venue is reachable and is the bound paper account;
- one reconciliation of the book with the venue returns `RECONCILED`.
  `PENDING_SETTLEMENT` (orders not yet booked), any break, or a book that cannot
  be read does not count.

It then asks `require_resume_authorized` (the gate in the kill switch), which
also refuses while a blocking incident is open or the kill recorded an owned
order as unresolved. A refusal prints `REFUSED: KILL_RESUME_NOT_AUTHORIZED`
followed by one line for each reason, and changes nothing.

`resume` reads the venue. It sends nothing that could change the account.
Without `--confirm` it prints what it found and what it would do, and writes
nothing. With `--confirm` it writes `ACTIVE` with the reason `OPERATOR_RESUMED`,
reads the record back and verifies it. **It does not arm.** Arming stays its
own step.

**Resolving an incident** is your statement that it is settled. The note is
required, is recorded as yours with the time, and is kept in the incident's
history. `paper-ops incident acknowledge --id <id>` records only that you have
seen it; an acknowledged incident still blocks. If a run finds the same
condition again, it reopens the same incident.

**Do not work around any of this by editing `.operations/kill_switch.json` or
anything under `.operations/incidents/`.** A hand edit either fails
verification, which reads as killed, or passes and makes the record lie.

### The first start

The real runtime is `KILLED / CONTROL_STATE_UNVERIFIABLE` and not armed. Every
run so far ended `KILLED` and opened incidents, which have to be resolved before
`resume` will pass. Do the steps between ticks, not around 09:35, 12:00 or
16:00: a tick that runs while the runtime is still killed opens the incidents
again.

1. Read the state. Expect `kill state : KILLED (CONTROL_STATE_UNVERIFIABLE)` and
   `armed : False`:

   ```bash
   uv run stock-screener paper-ops status
   ```

2. Check the runtime is the installed deployment (after P2-T4). Expect a V4
   binding, `operator inputs : COMPLETE`, and the calendar
   `US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2028Q1_V1, last session 2028-03-31`:

   ```bash
   uv run stock-screener paper-ops runtime-status
   ```

3. Check the paper venue answers, read-only. This reads the account; it sends
   no order:

   ```bash
   uv run stock-screener paper-ops runtime-smoke
   ```

4. Arm for the mode the tick will run, which is `mode` in
   `~/.config/alphatrader/tick.toml`. Every run needs an arm that covers its mode.
   An `EXTERNAL_PAPER` arm also covers `OBSERVE_ONLY`, but not the reverse. Use
   a name you will recognise. `--expires-at` is optional and has no default;
   whether the grant should expire is your decision:

   ```bash
   uv run stock-screener paper-ops arm --confirm --mode OBSERVE_ONLY --id <grant-name>
   ```

5. List the open incidents, and send the list to the orchestrator:

   ```bash
   uv run stock-screener paper-ops show-incidents
   ```

   Each one prints its id, severity, status, code, when it was opened and
   whether it blocks. On the real runtime, expect incidents left by the killed
   runs:
   - `CONTROL_STATE_UNVERIFIABLE` (`CRITICAL`): no kill-switch record existed;
   - `PAPER_OPERATIONS_KILLED` (`BLOCKING`): the switch was not `ACTIVE`;
   - `PAPER_OPERATIONS_NOT_ARMED` (`BLOCKING`): if any run happened before
     step 4.

   Any other code is a real finding: look it up in [Reason codes](#reason-codes)
   and agree it with the orchestrator before resolving it.

6. Resolve each one you have agreed is explained, saying why:

   ```bash
   uv run stock-screener paper-ops incident resolve --id <incident-id> --note "first start: no control record existed before resume"
   ```

7. See what `resume` would do. Expect `reconciliation : RECONCILED`,
   `open blocking incidents : 0` and
   `would resume: KILLED -> ACTIVE (OPERATOR_RESUMED)`:

   ```bash
   uv run stock-screener paper-ops resume
   ```

   If it prints `REFUSED`, nothing changed. Each `-` line under it names one
   reason. Deal with those, or send them to the orchestrator.

8. Resume. Expect `RESUMED: KILLED -> ACTIVE (OPERATOR_RESUMED), written, read
   back and verified`:

   ```bash
   uv run stock-screener paper-ops resume --confirm
   ```

9. Check with `paper-ops status` that `kill state` is `ACTIVE` and `armed` is
   `True`. After the next tick, run [the daily check](#1-the-daily-check). The
   run's `status` must not be `KILLED`.

### After a halt

1. Find out what stopped it. Read the dated tick log (look for `BLOCKED:`,
   `STOPPED:`, `REFUSED:`, `FAILED:` and the `status` line), then:

   ```bash
   uv run stock-screener paper-ops status
   uv run stock-screener paper-ops show-incidents
   uv run stock-screener paper-ops runtime-status
   ```

2. Look each code up in [Reason codes](#reason-codes) and take its first
   action.
3. Send the log and the three outputs to the orchestrator, and agree the cause
   before changing anything.
4. Fix the cause with the command its row names, if it names one.
5. If the halt was a disarm or an expired grant, re-arm (step 4 of the first
   start).
6. Resolve each incident whose cause is settled, with a note (step 6 of the
   first start). Leave unresolved any you cannot yet explain.
7. If the switch is `KILLED` or `PAUSED`, run `resume` without `--confirm`,
   read what it found, then run it with `--confirm` (steps 7 and 8 of the first
   start). If it refuses, the runtime stays stopped. That is the gate working,
   not a fault to work around.
8. Let the next tick run. Do not start `run-due` for a slot that already ran.

## 5. The forward test's manual steps

The forward test (the H2 prospective stream) is separate from paper trading. It
places no orders, reads the frozen research database, and is run by hand: the
tick does not run it. Its commands have stages but the reference pages give them
no clock times. The rules below come from
[the capture pipeline](../reference/prospective-capture.md),
[the shadow runner](../reference/prospective-runner.md) and each command's own
help text.

**For the 2026-12-31 forward-test decision and its execution packet:**

| Order | Command | When, as the pages state it | Clock time stated? |
| --- | --- | --- | --- |
| 0 | `prospective status` | any time. It fetches nothing and changes nothing. The runner must have been armed no later than the close of the preceding session (2026-12-30), and the capture page reports the December window armed | — |
| 1 | `prospective seal-predecision` | on the decision day, **before the decision instant** ("stage A, before the instant"; the universe must be "retrieved at or before the instant") | **no**. The pages do not give the instant as a clock time, or how early stage A may run |
| 2 | `prospective capture-decision` | **after the close** of 2026-12-31 (its help text), once the instant is reached; earlier it refuses with `DECISION_INSTANT_NOT_REACHED` | **no** latest time is stated |
| 3 | `prospective capture-execution-reference --decision-session 2026-12-31` | **after the execution session opens** ("stage E: the execution session's open"); earlier it refuses with `EXECUTION_SESSION_NOT_OPEN` | **no** latest time is stated |

```bash
uv run stock-screener prospective status
uv run stock-screener prospective capture-readiness
uv run stock-screener prospective seal-predecision
uv run stock-screener prospective capture-decision
uv run stock-screener prospective capture-execution-reference --decision-session 2026-12-31
```

Each takes `--database <path>` for the frozen research database
(`stage9k.db` by default). `capture-readiness` reports whether a capture can
actually run; the pages give it no time.

**Relative to the paper runtime's slots.** Neither page relates these steps to
the paper runtime's 16:00 decision or 09:35 execution, and neither says
whether they may run while a tick runs. The execution session is the next
session after 2026-12-31; on the operational calendar that is 2027-01-04.

**Stage A cannot be redone.** `seal-predecision` captures the broker's current
asset list, which cannot be asked later what it said at the close. If it is not
run before the instant, the decision cannot be captured. A missed session is
refused with `MISSED_DECISION_NOT_BACKFILLABLE` and never reconstructed.

The capture gates, from the capture pipeline page:

| Failure | Means |
| --- | --- |
| `MISSED_DECISION_NOT_BACKFILLABLE` | the session was already missed |
| `SEMANTIC_RESEARCH_CHANGE` | the code fingerprint moved since the arm |
| `COMMIT_DRIFT` | the checked-out commit moved since the arm |
| `DECISION_INSTANT_NOT_REACHED` | run before the instant |
| `SOURCE_INCOMPLETE` | the input package is not complete |
| `DECISION_INPUT_PACKAGE_INCOMPLETE` | fewer than six input fingerprints |
| `CALENDAR_BINDING_MISMATCH` | the session source is not the authoritative one |
| `NO_PRIOR_DECISION` | no decision to price |
| `EXECUTION_SESSION_NOT_OPEN` | the execution session has not opened |

For every one of them, the first action is the same: stop, do not retry with
other options, and send the output to the orchestrator.

**Open question: which commit runs the capture.** `COMMIT_DRIFT` refuses a
capture when HEAD has moved since the forward test was armed, while the paper
runtime needs the current `main`. Neither page says how both run on one machine.
Settle it with the orchestrator before 2026-12-31.

[R1.10 window certification](../reference/prospective-window.md) gives the
frozen capture sequence and further checkpoints; this page does not schedule
them.

## 6. The calendar's end

The operational calendar is `US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2028Q1_V1`.
It covers 2026-10-12 to **2028-03-31**. Every month end through February 2028
has its execution session: the 2027-12-31 decision executes on 2028-01-03.

- On 2028-03-31 the 16:00 decision slot opens. The strategy refuses it with
  `STRATEGY_NO_EXECUTION_SESSION`, because the calendar holds no session after
  it. The tick exits 2 and alerts.
- From 2028-04-01 (New York date), every tick fails with
  `REFUSED: CALENDAR_EXHAUSTED: ...` and exits 1 with an alert, and
  `paper-ops run-due` prints `STOPPED: CALENDAR_EXHAUSTED: ...`.
  `paper-ops runtime-status` prints the same refusal in place of its next slots.

Nothing runs past the end until the calendar is extended again, which is a code
change. **The next extension is due before 2028-02-15**, so that it is deployed
well ahead of the March 2028 decision.

The calendar's holidays and early closes were checked against NYSE's
[Holidays & Trading Hours](https://www.nyse.com/markets/hours-calendars) page,
read 2026-12-05. If NYSE announces an unscheduled closure, the calendar does not
know about it: the session shows as eligible with no run. Escalate it.

Deploy a new calendar version outside a slot's window, not between a slot's
first run and a retry of it. A slot's run id digests the calendar, so a retry
after the deploy is not recognised as the same run. A retried decision slot
still does not decide twice: it finds the session's stored decision and recovers
it.

## 7. The machine

The runtime runs on the Linux mini PC (plan task P2-T1) under the four
`systemd` timers from [the scheduling how-to](schedule-paper-operations.md):
08:30, 09:35, 12:00 and 16:00 New York time on weekdays. A fifth,
`alphatrader-fundamentals.timer`, refreshes the fundamentals at 02:15.

**Check the timers and the logs:**

```bash
TZ=America/New_York systemctl list-timers 'alphatrader-tick-*' alphatrader-fundamentals.timer
systemctl status alphatrader-tick.service
journalctl -u alphatrader-tick.service --since today --no-pager
tail -n 50 ~/.local/state/alphatrader/tick/tick-$(TZ=America/New_York date +%F).log
systemctl status alphatrader-fundamentals.service
tail -n 20 ~/.local/state/alphatrader/tick/fundamentals-$(TZ=America/New_York date +%F).log
```

All five timers must be listed with a `NEXT` time.

**Check what a tick would do at an instant**, without running anything:

```bash
uv run --frozen python scripts/alphatrader_tick.py --dry-run \
  --config ~/.config/alphatrader/tick.toml --at 2027-01-29T16:00:05-05:00
```

**What an alert means.** A tick sends one alert when it exits non-zero. It is
one line of at most 300 characters, starting `AlphaTrader tick <date> <time> ET:`
and followed by:

| Exit | Then | Means | First action |
| --- | --- | --- | --- |
| 1 | `FAILED:` or `REFUSED:` | a step failed, or the tick refused to start: clock not NTP-synchronised, config file refused, settings did not load, `CALENDAR_EXHAUSTED`, `run-daily` failed, or `run-due` ran a slot other than the one planned | read the dated log; fix the named cause (for the clock: `sudo timedatectl set-ntp true`) |
| 2 | `BLOCKED: run-due BLOCKED <CODE>` or `BLOCKED: run-due STOPPED <CODE>` | `run-due` refused the run, or the run ended without completing. `<CODE>` is then the run's status (`BLOCKED`, `KILLED`, `PAUSED` or `MISSED`), and the log's `BLOCKED: <status>: <reason>` line names the cause | look `<CODE>`, or the code in the reason, up in [Reason codes](#reason-codes) |
| 3 | `BUSY:` | something else held the tick's lock, so this tick ran nothing: the previous tick was still running, or a [daily digest](publish-the-daily-digest.md) was reading | read the previous tick in the log, and `digest-YYYY-MM-DD.log` beside it. Once the lock is free, if the slot's window is still open, start one tick by hand, as after a reboot (below) |

Every run that did not complete is alerted, once, as exit 2 (point 2 at the top
of this page). It is not retried: a run is final for its slot.

An alert starting `AlphaTrader fundamentals <date>: FAILED:` is the nightly
refresh, not a tick: `update-fundamentals` failed, was stopped at its four-hour
limit, or could not start. See *When the nightly refresh alerts* under
[The monthly cycle](#2-the-monthly-cycle).

**After a power cut or a reboot:**

1. Check the clock is synchronised: `timedatectl show -p NTPSynchronized --value`
   must print `yes`.
2. Check the three timers are listed (above). They are enabled, so they start
   with the machine.
3. A tick missed while the machine was off is not run late (`Persistent=false`).
   If a slot's window is still open when the machine is back, start one tick by
   hand. It runs the open slot exactly as a timer would:

   ```bash
   sudo systemctl start alphatrader-tick.service
   ```

4. Run the daily check. A slot whose window closed while the machine was off is
   recorded as missed by the next `run-due`. `paper-ops runtime-status` lists it
   under `missed slots`.
5. If the power went off during a run, a run of the same slot started while its
   window is still open recovers it under the same run id. A run that held the
   lease (an `EXTERNAL_PAPER` run, or any run while it booked fills) keeps
   holding it, and later runs are blocked with `RUN_ALREADY_ACTIVE` until it is
   recovered. The lease is never taken over because it is old. Tell the
   orchestrator.

## 8. What never to do

- **Never edit, delete or copy files under `.operations/` by hand.** The kill
  switch, the arming grant, the incidents, the run journal and its anchor, the
  ledgers and the decisions are verified records. A hand edit either fails
  verification, which kills the runtime, or passes silently and makes the record
  lie.
- **Never place or close a trade by hand in the paper account the runtime
  trades.** The reconciliation compares the book with the account before every
  run. A position or order the runtime did not make is a break that blocks every
  later run, and nothing repairs it automatically. The one exception is
  cancelling an order the runtime sent, when it needs cancelling and the
  orchestrator agrees: a kill does not cancel it, and the next run settles it as
  cancelled.
- **Never re-run a decision.** A decision is taken once, at the month-end close.
  `run-due` will not run a slot twice. Do not start one with different options
  to get around that, and do not take a missed decision the next morning: it
  would be made on information the close did not contain.
- Never pull, switch branches or edit the clone on the operations machine
  without the orchestrator's agreement. Runs record the commit they ran, and the
  forward test's capture refuses a commit that moved since its arm
  (`COMMIT_DRIFT`).
- Never put a credential in the tick config file, an alert command, a log you
  share, or a message to the orchestrator.

## 9. Who decides what

From the [task protocol](../reference/plan/protocol.md):

| Role | Who | Decides |
| --- | --- | --- |
| **Owner** | Aziz | Merges every pull request. Makes every decision only an owner can: money, credentials, approvals, arming, and anything on a real account. Runs every command on this page. |
| **Orchestrator** | the Claude session the owner handed the project to | Reads the logs and outputs the owner sends, explains incidents, and recommends the next step. Never merges, never arms, never runs a command against the real runtime. |
| **Implementing agent** | a Claude Code session started for one plan task | Changes code through one pull request. Never touches the real runtime. |

A new number nobody approved (a limit, a window, a threshold), an arm, a mode
change, resolving an incident, a resume and anything on the paper account are
the owner's decisions. The orchestrator explains an incident before the owner
resolves it.

## Reason codes

Every code below comes from the code: the refusal classes in
`paper_operations/errors.py`, `paper_runtime/errors.py` and
`strategies/errors.py`, the critical kill set in `paper_operations/kill_switch.py`,
every reason a kill or incident is recorded with in `paper_operations/`,
`paper_runtime/` and the CLI, and the execution-journal refusals the runtime
raises. `tests/integration/test_p1_t7_operator_runbook.py` collects them and
fails if one is missing here.

Codes reach you in five ways: the tick log and alert (`BLOCKED: <CODE>: ...`,
`STOPPED: <CODE>: ...`), `paper-ops status` (`kill state : KILLED (<CODE>)`),
`paper-ops show-incidents` (one line per incident with its code), a run's
blockers (`<CHECK>: <CODE>`), and a command's refusal.

**Severity of an incident.** A code in the critical set opens a `CRITICAL`
incident and kills the runtime. Every other code opens a `BLOCKING` incident,
which stops new orders but does not kill. Neither can be cleared with a command
today.

**The default first action**, wherever a row says *escalate*: stop, do not
retry, and send the tick log with `paper-ops status`, `paper-ops show-incidents`
and `paper-ops runtime-status` to the orchestrator.

### Health checks

Every run evaluates these. A failed check shows as `<CHECK>: <CODE>` in the run's
blockers and opens an incident with its code. In `OBSERVE_ONLY` a failed check
does not stop the run, but the incident is still recorded.

| Check | Fails with | Means |
| --- | --- | --- |
| `OPERATIONS_ARMED` | `PAPER_OPERATIONS_NOT_ARMED` | no arm covers this mode |
| `KILL_SWITCH_ACTIVE` | `PAPER_OPERATIONS_KILLED` or `PAPER_OPERATIONS_PAUSED` | the kill switch is not `ACTIVE` |
| `CONTROL_STATE_VERIFIED` | `CONTROL_STATE_UNVERIFIABLE` | the kill switch record is missing, unreadable, or was written killed for that reason |
| `EXECUTION_JOURNAL_VERIFIED` | `BLOCKED_LOCAL_INTEGRITY` | the execution journal does not verify |
| `ACCOUNTING_LEDGER_VERIFIED` | `BLOCKED_LOCAL_INTEGRITY` | the accounting ledger does not verify |
| `OPERATIONS_JOURNAL_VERIFIED` | the journal's own code, e.g. `OPERATIONS_JOURNAL_CHAIN_BROKEN` | the run journal does not verify |
| `PAPER_ENVIRONMENT_PROVEN` | `BROKER_ENVIRONMENT_NOT_PROVEN_PAPER` | the venue could not be proven to be the paper environment |
| `ACCOUNT_BINDING_MATCHED` | `BROKER_ACCOUNT_MISMATCH` | the venue answered for another account |
| `PROVIDER_REACHABLE` | `BLOCKED_PROVIDER_UNAVAILABLE` | the paper venue could not be reached |
| `STARTUP_RECONCILIATION_CLEAN` | `BLOCKED_RECONCILIATION_BREAK` | the book and the account disagree |
| `NO_REMOTE_STATE_UNKNOWN` | `BLOCKED_REMOTE_STATE_UNKNOWN` | an order's state at the venue is unresolved |
| `NO_UNEXPECTED_REMOTE_ORDER` | `BLOCKED_RECONCILIATION_BREAK` | the venue holds an order the runtime did not place |
| `NO_UNEXPLAINED_REMOTE_POSITION` | `BLOCKED_RECONCILIATION_BREAK` | the venue holds a position the book does not account for |
| `REQUIRED_INPUTS_PRESENT` | `REQUIRED_OPERATIONAL_INPUT_MISSING` | a decision's score cross-section is missing |
| `REQUIRED_INPUTS_FRESH` | `STALE_OPERATIONAL_INPUT` | a decision's cross-section is for another session |
| `SESSION_ELIGIBLE` | `OPERATIONS_SESSION_NOT_ELIGIBLE` | no slot is open at this instant |
| `NO_OVERLAPPING_RUN` | `RUN_ALREADY_ACTIVE` | another run holds the lease |
| `NO_BLOCKING_INCIDENT` | `BLOCKED_OPEN_INCIDENT` | a blocking incident is still open |

### Kill switch and incident reasons

| Code | Means | First action |
| --- | --- | --- |
| `OPERATOR_KILL` | you ran `paper-ops kill` | when the cause is understood, `paper-ops resume` (see [Restarting](#4-restarting-after-a-halt)) |
| `OPERATOR_PAUSE` | you ran `paper-ops pause` | when the cause is understood, `paper-ops resume` |
| `OPERATOR_RESUMED` | you ran `paper-ops resume --confirm` and its gate passed; the switch is `ACTIVE` | none. Resuming does not arm: check `armed` in `paper-ops status` |
| `OPERATOR_ARMED` | the default reason for setting the switch `ACTIVE`; written only by the soak drills, in their own directory | none |
| `DRILL_KILL` | a soak drill's kill, written in the drill's own directory, never the runtime's | none |
| `KILL_COMPLETE` | a kill after which every owned order was proven terminal. No runtime code writes it today | none |
| `BROKER_ACCOUNT_MISMATCH` | **critical, kills.** The venue answered for a different account from the bound one | escalate. Do not change credentials to make it pass |
| `BROKER_ENVIRONMENT_NOT_PROVEN_PAPER` | **critical, kills.** The venue could not be proven to be the paper environment | escalate |
| `LIVE_TRADING_NOT_AUTHORIZED` | **critical, kills.** A live host, key or mode was named. There is no live trading | escalate. Check nothing in the configuration points at a live host |
| `LEDGER_INTEGRITY_FAILURE` | **critical, kills.** The accounting ledger does not verify | escalate |
| `EXECUTION_JOURNAL_INTEGRITY_FAILURE` | **critical, kills.** The execution journal does not verify | escalate |
| `DUPLICATE_ACCOUNTING_FILL` | **critical, kills.** A fill would be booked twice | escalate |
| `CONTROL_STATE_UNVERIFIABLE` | **critical, kills.** The kill switch record is missing or unreadable, so the runtime treats itself as killed. This is the real runtime's state today | follow [the first start](#the-first-start): resolve the incidents, then `paper-ops resume`. Do not create or edit the file by hand |
| `ORDER_STUCK_OUTSTANDING` | **blocking.** The venue reports an order of ours finished in a state the order lifecycle cannot record from where the execution journal holds it, for example rejected after a partial fill. The order stays outstanding, so every new plan is refused with `FILLS_AWAITING_SETTLEMENT`. The incident's detail names the order, its client order id, the venue's state and the journal's | escalate with `paper-ops show-incidents`. Do not touch the order in the broker's site. Resolving the incident (`paper-ops incident resolve`) while the order is still stuck only reopens it at the next run |

### Operations refusals

From `paper_operations/errors.py`. They stop a run, or refuse a `paper-ops`
command.

| Code | Means | First action |
| --- | --- | --- |
| `PAPER_OPERATIONS_NOT_ARMED` | no arm, or the arm does not cover this run's mode | arm for the mode (`paper-ops arm`) |
| `PAPER_OPERATIONS_AUTHORIZATION_EXPIRED` | the arm's `--expires-at` has passed; nothing is authorised | re-arm, if you still intend to run |
| `PAPER_OPERATIONS_AUTHORIZATION_INVALID` | an arm without an id, or naming a wildcard account | re-arm with an `--id` |
| `OPERATIONS_ACCOUNT_BINDING_MISMATCH` | the arm covers a different account from the one the run would act on | escalate |
| `LIVE_OPERATIONS_NOT_AUTHORIZED` | an arm names an environment other than paper | escalate |
| `PAPER_OPERATIONS_KILLED` | the kill switch is `KILLED` | see [Restarting](#4-restarting-after-a-halt) |
| `PAPER_OPERATIONS_PAUSED` | the kill switch is `PAUSED` | see [Restarting](#4-restarting-after-a-halt) |
| `KILLED_WITH_UNRESOLVED_REMOTE_ORDER` | killed, and an owned order's fate at the venue is unknown. No runtime code records it today | escalate. Do not touch the order in the broker's site |
| `KILL_RESUME_NOT_AUTHORIZED` | `paper-ops resume` was refused: no clean reconciliation, an open blocking incident, an unresolved owned order, or the switch changed while it was checking. Nothing was changed | read the `-` lines under the refusal; resolve explained incidents; escalate a reconciliation that is not `RECONCILED` |
| `OPERATIONS_RUN_NOT_DUE` | no slot is due at this instant | none |
| `MISSED_OPERATIONAL_RUN` | the slot's window closed before `run-due` looked; nothing is run late | none: check why the tick did not run (machine off, timer disabled) |
| `OPERATIONS_SESSION_NOT_ELIGIBLE` | no scheduled slot is open at this instant | none, unless a tick reported it during a slot: then escalate |
| `UNKNOWN_OPERATIONS_SESSION` | the session is not in the calendar | escalate |
| `INVALID_OPERATIONS_SCHEDULE` | the schedule's configuration is invalid | escalate (a code defect) |
| `RUN_ALREADY_ACTIVE` | another run holds the lease | check no other `run-due` is running; if none, escalate (see [After a power cut](#7-the-machine)) |
| `RUN_ALREADY_COMPLETED` | this slot already ran and finished; nothing was run again. If the first run did not complete, `run-due` exits 1 with its status again | none: read the first run's result. A blocked slot is not retried; the next slot is the next chance |
| `RUN_LEASE_HELD_ELSEWHERE` | a run tried to release another run's lease | escalate |
| `RUN_LEASE_NOT_HELD` | a run tried to refresh a lease it does not hold | escalate |
| `OPERATIONS_RUN_IDENTITY_MISMATCH` | a run's identity does not match its record. No code raises it today | escalate |
| `INVALID_OPERATIONS_RUN_TRANSITION` | the run journal refused an illegal state change | escalate |
| `STALE_OPERATIONAL_INPUT` | the decision's score cross-section is for another session | check in the tick log that `run-daily` finished for the session; escalate. This decision is not retried |
| `REQUIRED_OPERATIONAL_INPUT_MISSING` | the decision has no score cross-section; the detail says why (no snapshot for the session, or the store could not be read) | repair the cause the detail names before the next decision; this one is not retried |
| `INVALID_FRESHNESS_POLICY` | an input declared an invalid freshness rule | escalate (a code defect) |
| `OPERATIONS_HEALTH_NOT_READY` | the health report is not healthy, so mutation is refused | read the failed checks in the run's blockers |
| `BLOCKED_PROVIDER_UNAVAILABLE` | the paper venue could not be reached; the local simulator is never used instead | check the machine's network; the next slot tries again |
| `BLOCKED_RECONCILIATION_BREAK` | the book and the account disagree, or an order or position is unexplained | escalate. Do not trade by hand to make them agree |
| `BLOCKED_REMOTE_STATE_UNKNOWN` | an order's state at the venue is unresolved; the whole account is blocked | escalate |
| `BLOCKED_LOCAL_INTEGRITY` | the execution journal or the accounting ledger does not verify | escalate |
| `BLOCKED_OPEN_INCIDENT` | a blocking incident is open | run `paper-ops show-incidents` and look up its code; once its cause is settled, `paper-ops incident resolve` |
| `OPERATIONS_STORE_INVALID` | an operations record names something that does not exist | escalate |
| `OPERATIONS_PARTIAL_RECORD` | an operations record could not be read | escalate |
| `OPERATIONS_JOURNAL_CHAIN_BROKEN` | the run journal's hash chain does not verify | escalate |
| `OPERATIONS_JOURNAL_TRUNCATED` | the run journal has fewer entries than its anchor records | escalate |
| `OPERATIONS_ANCHOR_REGRESSION` | an append would move the journal's anchor backward | escalate |
| `FORBIDDEN_OPERATIONS_NAMESPACE` | the operations root lies inside another trust domain (evidence, research, ledgers) | escalate |
| `INVALID_SOAK_PROTOCOL` | a soak protocol is invalid | escalate (soak only) |
| `SOAK_PROTOCOL_DRIFT` | the soak protocol moved since it was frozen | escalate (soak only) |
| `SOAK_NOT_ACTIVATED` | no soak is activated | none, unless you are running a soak |
| `SOAK_ALREADY_ACTIVATED` | a soak is already activated | none |
| `SOAK_RETROSPECTIVE_OBSERVATION` | a soak observation predates the soak | escalate (soak only) |
| `SOAK_OBSERVATION_INVALID` | a soak observation is invalid | escalate (soak only) |
| `SOAK_ACTIVATION_PRECONDITION_FAILED` | a soak's activation precondition failed. No code raises it today | escalate (soak only) |
| `SOAK_PROMOTION_GATE_FAILED` | the soak drills did not behave as expected | escalate (soak only) |
| `OPERATIONS_AUTHORITY_EXCEEDED` | operations attempted something outside its authority. No code raises it today | escalate |
| `VENUE_FALLBACK_NOT_AUTHORIZED` | a fallback to another venue was attempted. No code raises it today | escalate |
| `INCIDENT_AUTO_REPAIR_NOT_AUTHORIZED` | an automatic actor tried to resolve a blocking incident | escalate |

### Runtime refusals

From `paper_runtime/errors.py`. `run-due` prints `STOPPED: <CODE>: ...` when one
stops it before the run starts, and `BLOCKED: <CODE>: ...` when one stops the
run; that run is recorded `BLOCKED` with the code. If one stops a run after an
order already reached the venue, the run is recorded `FAILED` with the orders
sent, and `run-due` prints `FAILED: FAILED: <CODE>: ...`: escalate, and do not
touch the orders in the broker's site. The deployment and bootstrap codes are
refusals of those commands.

| Code | Means | First action |
| --- | --- | --- |
| `RUNTIME_NOT_BOUND` | no runtime binding exists under `.operations/` | check you are in the right clone; escalate |
| `RUNTIME_ALREADY_BOUND` | a different binding is already present | escalate |
| `RUNTIME_BINDING_INVALID` | the binding could not legitimately exist, or the configured account is not the bound one | escalate. Do not change credentials to make it pass |
| `RUNTIME_BINDING_UNREADABLE` | a binding exists and cannot be trusted | escalate |
| `RUNTIME_GENERATION_MISMATCH` | the records on disk belong to another lineage | escalate |
| `RUNTIME_STRATEGY_MISMATCH` | the strategy is not the bound build | escalate; check the clone is on the expected commit |
| `RUNTIME_STRATEGY_NOT_RESOLVABLE` | the binding names a strategy this build cannot construct | escalate; check the clone is on the expected commit |
| `RUNTIME_LIVE_NOT_AUTHORIZED` | live was named. There is no live | escalate |
| `RUNTIME_RISK_POLICY_NOT_AUTHORED` | the risk policy file is missing. The message names the state the runtime is in | if it follows an interrupted install, run the same `paper-ops deployment-install` again; otherwise escalate |
| `RUNTIME_SYMBOL_MAPPING_NOT_AUTHORED` | the symbol mapping is missing | escalate |
| `RUNTIME_DEPLOYMENT_UNIVERSE_NOT_AUTHORED` | the deployment universe is missing | escalate |
| `RUNTIME_DEPLOYMENT_CAPABILITY_NOT_AUTHORED` | the deployment capability is missing | escalate |
| `RUNTIME_STRATEGY_AUTHORIZATION_NOT_AUTHORED` | the strategy grant is missing | escalate |
| `RUNTIME_ACCOUNT_IDENTITY_NOT_AUTHORED` | the account identity is missing | escalate |
| `RUNTIME_OPERATOR_INPUT_UNREADABLE` | an operator artefact could not be read | escalate |
| `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH` | an operator artefact does not digest to what the binding names: tampered, drifted or the wrong file | escalate. Do not replace the file by hand |
| `RUNTIME_DEPLOYMENT_CAPABILITY_UNPROVEN` | the capability was not proven for this deployment | escalate |
| `RUNTIME_IDENTITY_NOT_IN_DEPLOYMENT_UNIVERSE` | a security is outside the deployment universe | escalate |
| `RUNTIME_REBIND_HISTORY_BROKEN` | the binding history does not verify | escalate |
| `RUNTIME_REBIND_REFUSED` | a rebind was refused | escalate |
| `RUNTIME_REBIND_PRECONDITION_FAILED` | the runtime was not in a state a rebind accepts | escalate |
| `BOOTSTRAP_NOT_CONFIRMED` | `paper-ops bootstrap-runtime` ran without its confirmation | none: the runtime is already bootstrapped; do not bootstrap again |
| `BOOTSTRAP_ENVIRONMENT_NOT_PROVEN` | bootstrap could not prove the paper venue | escalate |
| `BOOTSTRAP_ACCOUNT_MISMATCH` | bootstrap reached another account | escalate |
| `PAPER_BOOK_BOOTSTRAP_POSITION_STATE_NOT_EMPTY` | bootstrap found positions in the account | escalate |
| `BOOTSTRAP_OPEN_ORDERS_PRESENT` | bootstrap found working orders in the account | escalate |
| `BOOTSTRAP_CASH_FIELD_AMBIGUOUS` | no venue cash field matches the book's cash | escalate |
| `BOOTSTRAP_ALREADY_DONE` | this root already holds an opened book | none: do not bootstrap again |
| `DECISION_NOT_FOUND` | no frozen decision exists for the session claimed | escalate |
| `DECISION_TAMPERED` | a stored decision does not match its fingerprint | escalate |
| `DECISION_NOT_YET_EXECUTABLE` | its execution session has not arrived | none |
| `DECISION_EXECUTION_WINDOW_MISSED` | its execution window closed; it is never executed late | none: tell the orchestrator the month was missed |
| `DECISION_ALREADY_EXECUTED` | it has already been executed, or is terminal | none |
| `MISSED_STRATEGY_DECISION` | a decision slot closed without a decision | tell the orchestrator the month was missed; the next month decides normally |
| `MISSED_STRATEGY_EXECUTION` | an execution slot closed without executing; the decision is now `EXECUTION_MISSED` | tell the orchestrator; it is never filled later |
| `SCORE_SOURCE_NOT_AUTHORITATIVE` | the scores did not come from the frozen score authority | escalate |
| `SCORE_SNAPSHOT_UNAVAILABLE` | no usable score cross-section exists | check `run-daily` finished for the session; escalate |
| `RISK_OUTPUT_EXCEEDS_STRATEGY_AUTHORITY` | risk granted exposure the strategy did not request; execution is refused, not trimmed | escalate |
| `STATE_DRIFT_SINCE_APPROVAL` | the book moved between approval and the first order | escalate |
| `RISK_POLICY_NOT_BOUND` | the runtime names no approved risk policy | escalate |
| `OPERATIONS_MODE_FORBIDS_MUTATION` | the run's mode permits no order; in `OBSERVE_ONLY` this is the execution slot's expected result | none in `OBSERVE_ONLY`; otherwise escalate |
| `FILL_ADMISSION_WOULD_REGRESS` | a venue fill is dated before what the book already holds; nothing of the batch is booked. Refusing an earlier batch, the run is recorded `BLOCKED`; refusing the batch this run just sent, it is recorded `FAILED` with the orders sent | escalate |
| `FILL_ADMISSION_REFUSED` | accounting would refuse a fill of the batch; nothing of it is booked. Recorded `BLOCKED` or `FAILED` as for `FILL_ADMISSION_WOULD_REGRESS` | escalate |
| `FILLS_AWAITING_SETTLEMENT` | orders at the venue have not settled into the book, so no new plan is sized. Raised before any order; the run is recorded `BLOCKED` with this code | none if it clears at the next observation; escalate if it persists, and check `paper-ops show-incidents` for `ORDER_STUCK_OUTSTANDING` |
| `BATCH_EXCEEDS_EXECUTION_WINDOW` | the plan has more orders than can be sent before the window closes, so none is sent. The run is recorded `BLOCKED` with this code | escalate |
| `CALENDAR_EXHAUSTED` | the instant is after the calendar's last session (2028-03-31) | see [The calendar's end](#6-the-calendars-end) |
| `DEPLOYMENT_STAGING_REFUSED` | `deployment-plan` could not stage where or from what it was asked | read the message; escalate |
| `DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH` | a reviewed artefact does not digest to its recorded or expected fingerprint | escalate |
| `DEPLOYMENT_VENUE_UNREADABLE` | the venue's instrument list could not be read, or it lists one symbol with more than one active asset (the message names them) | for an unreadable list, retry the staging later; for a symbol with two active assets, escalate: a retry reads the same list |
| `DEPLOYMENT_INSTALL_REFUSED` | the staging directory cannot be installed | read the message; escalate |
| `DEPLOYMENT_STAGED_ARTEFACT_MISMATCH` | a staged file does not match its manifest or disagrees with another | escalate. Do not edit the staging directory |
| `DEPLOYMENT_GRANT_DOES_NOT_COVER_UNIVERSE` | the staged grant does not authorise the staged strategy over the staged universe | escalate; a new grant is the owner's (`paper-ops deployment-grant`) |
| `DEPLOYMENT_TARGET_MISMATCH` | the staging was made against another binding | re-stage against this runtime; escalate |
| `DEPLOYMENT_RUNTIME_NOT_QUIESCENT` | the runtime is armed, a run holds the lease, or something is unresolved | disarm, wait for the run to finish; escalate if it persists |
| `DEPLOYMENT_RISK_POLICY_ALREADY_PRESENT` | the root holds a risk policy the install could only mix with the old binding | escalate; the decision is the owner's |
| `DEPLOYMENT_INSTALL_INTERRUPTED` | an install step failed after its first write; the message names the state left | run the same `paper-ops deployment-install` again; escalate if it fails again |
| `DEPLOYMENT_GRANT_REFUSED` | a grant could not be drafted for the staging directory | read the message; escalate |

**The `Repeated symbols` line in a staging's `REVIEW.md`** counts the symbols
the venue listed more than once, usually a ticker reused after a delisting or a
rename, and names the first few. For each one, staging kept the row the venue
routes orders to, its one `active` asset, or with none active the lowest asset
id, which stays unroutable. `MANIFEST.json` lists every one under
`evidence.assets.repeated_symbols`, with the asset id kept and the ids set
aside.

### Strategy refusals

From `strategies/errors.py`. A strategy refusal ends the run as `BLOCKED`, and
`run-due` prints `BLOCKED: <CODE>: ...` (or `STOPPED:` if it happens while
composing). The tick exits 2.

| Code | Means | First action |
| --- | --- | --- |
| `STRATEGY_INPUT_AFTER_DECISION_TIME` | evidence postdates the decision: the session was scored, or scored again, after 16:00 | check in the tick log when `run-daily` ran; escalate. This decision is not retried |
| `STRATEGY_INPUT_NOT_ADMISSIBLE` | admissibility could not be established | escalate |
| `STRATEGY_INPUT_VERSION_MISMATCH` | the score bundle is not the frozen version | escalate |
| `STRATEGY_INPUT_INCOMPLETE` | a record lacks what admissibility needs; in `OBSERVE_ONLY`, also what a decision with no stored scores reports | check `run-daily` finished for the session; escalate. This decision is not retried |
| `STRATEGY_NO_DECISION_DUE` | the session is not a decision session | escalate |
| `STRATEGY_SESSION_NOT_IN_CALENDAR` | the session is not a market session | escalate |
| `STRATEGY_NO_EXECUTION_SESSION` | the calendar ends at the decision, so it could never execute (expected on 2028-03-31) | see [The calendar's end](#6-the-calendars-end) |
| `STRATEGY_NOT_AUTHORIZED` | no deployment grant covers this request | escalate |
| `STRATEGY_AUTHORIZATION_VERSION_MISMATCH` | the grant names another build | escalate |
| `STRATEGY_LIVE_NOT_AUTHORIZED` | live was requested. There is no live | escalate |
| `STRATEGY_STATE_UNREADABLE` | persisted strategy state could not be trusted | escalate |

### Execution journal refusals

The runtime raises these itself when it opens the execution journal before an
execution. Each means the journal's completeness cannot be established, so no
order is sent.

| Code | Means | First action |
| --- | --- | --- |
| `EXECUTION_ANCHOR_MISSING` | the journal has no head anchor, or its state is unrecognised | escalate |
| `EXECUTION_GENERATION_MISMATCH` | the journal belongs to another lineage | escalate |
| `EXECUTION_JOURNAL_HEAD_ANCHOR_MISMATCH` | the journal and its anchor disagree | escalate |
| `EXECUTION_JOURNAL_TRUNCATION_DETECTED` | the journal is shorter than its anchor records | escalate |

Other execution-engine codes can appear in a `STOPPED:` line when composing a
run fails. They are described in the [execution engine](../reference/execution-engine.md)
reference; the first action is to escalate.
