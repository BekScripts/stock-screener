---
type: reference
title: P1-T6 — A scheduler kit for the Linux operations machine
---

# P1-T6 — A scheduler kit for the Linux operations machine

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T2 |
| **Branch** | `feat/p1-t6-scheduler-kit` |
| **Size** | Medium |

**Revised 2026-12-03.** The owner chose a dedicated mini PC running Linux as
the operations machine (P2-T1). The first version of this task targeted the
owner's Mac (`launchd`, `pmset`, `osascript`); none of that applies now.

## Why

`stock-screener paper-ops run-due` runs whichever operational slot is due, but
nothing calls it. The repository ships no scheduler. The slots are short, and
a late run is refused:

| Slot | When (America/New_York) | Window |
| --- | --- | --- |
| Execution | 09:35 on the session after a decision | 25 minutes |
| Observation | 12:00 every session | 120 minutes |
| Decision | 16:00 on the last session of the month | 30 minutes |

The decision also needs that session's score snapshot to exist before it runs,
so the daily data refresh (`run-daily`) must have finished for the session
inside the decision window.

The operations machine is an always-on mini PC running a current Ubuntu Server
LTS (x86-64), with `systemd`. It is headless: the owner reaches it over SSH. It
holds the databases, `.evidence` and `.operations`, moved there from the
development Mac in P2-T1. Development and the implementing agents stay on the
Mac.

## What to change

1. **A tick script**, `scripts/alphatrader_tick.py` (PEP 723, per the scripts
   skill), that the scheduler calls. Each call:
   - **refuses to run on an unsynchronised clock.** If the system clock is not
     NTP-synchronised (`timedatectl show -p NTPSynchronized --value` is not
     `yes`), it runs nothing, logs why and exits non-zero. A run at the wrong
     time is worse than no run;
   - takes an exclusive lock (`fcntl.flock` on a file), so two ticks never
     overlap; a second tick exits at once and says so;
   - runs from the repository root through `uv run`, reading configuration
     only through the application's settings (never printing a secret);
   - on the last session of the month, runs `run-daily` for the session first,
     then `run-due`;
   - otherwise runs `run-due` only;
   - takes the mode (`OBSERVE_ONLY` or `EXTERNAL_PAPER`) from one small
     operator config file, `OBSERVE_ONLY` when the file is absent;
   - writes one dated log file per day under a configurable directory;
   - exits non-zero when any step fails;
   - treats `run-due` exiting 1 with a `BLOCKED: <code>: …` or `STOPPED: …`
     line (P1-T9) as **blocked, not failed to start**: it is never retried in
     the same tick, the alert names the code, and the run journal is where the
     owner looks next. Retrying a refused run would only repeat the refusal,
     and retrying a decision run could race the next one.
2. **Alerts reach the owner's phone, not a desktop.** The machine has no screen.
   On a failure or a block, the tick runs one alert command named in the
   operator config file (`alert_command`), passing a one-line message as an
   argument, never through a shell. With no command configured it only logs.
   Do not pick or sign up for a notification service: which one is the owner's
   decision. The how-to shows one working example of a command, clearly marked
   as an example.
3. **systemd units** under `scripts/systemd/`: a oneshot `alphatrader-tick.service`
   and timers whose `OnCalendar=` lines carry the zone explicitly, such as
   `Mon..Fri *-*-* 09:35:00 America/New_York`, so DST is handled by systemd
   and the machine's own time zone does not matter. One timer per slot time,
   plus the month-end refresh if you keep it separate. Set `Persistent=false`:
   a tick missed while the machine was off must not fire late. Use placeholders
   for the user and the paths, run as an unprivileged user (a user unit with
   lingering enabled, or a system unit with `User=`; pick one and say why), and
   document the install step in the how-to rather than installing
   automatically.
4. **The forward test rides along.** If `docs/reference/prospective-runner.md`
   and `prospective-capture.md` define when the forward-test capture commands
   must run, the tick runs them at those times too. If those docs do not say,
   report it rather than inventing a time.
5. **A how-to page**, `docs/how-to/schedule-paper-operations.md`, that takes the
   owner from a fresh clone on the mini PC to an installed, verified schedule:
   - installing the units;
   - `systemctl list-timers` to see the next fire times in New York time;
   - `journalctl` and the dated logs to check that a tick ran;
   - how to fire one tick by hand to test it;
   - how to turn the schedule off.

## Where to look

- `src/stock_screener/cli.py`: `paper-ops run-due` and `run-daily`. Search for
  the command names; line numbers have moved.
- `src/stock_screener/paper_operations/strategy_schedule.py`: slot times and
  windows.
- `src/stock_screener/paper_runtime/operational_calendar.py` and
  `src/stock_screener/execution/calendar.py`: how sessions and month ends are
  known. Reuse them; do not hard-code holidays.
- `docs/reference/prospective-runner.md`, `docs/reference/prospective-capture.md`.
- `.agents/skills/scripts/SKILL.md`.

## Acceptance criteria

1. The tick script's decision of what to run is a pure function of (clock,
   calendar, config), unit-tested across:
   - an ordinary session;
   - the last session of a month;
   - the session after it;
   - a weekend;
   - a market holiday;
   - a time outside every window;
   - both sides of a DST change.
2. A second concurrent tick exits without running anything.
3. An unsynchronised clock runs nothing and exits non-zero (the sync check is
   injected in tests; no test calls `timedatectl`).
4. A failing `run-daily` on month end stops before `run-due` and exits
   non-zero.
5. The mode defaults to `OBSERVE_ONLY` when the config file is absent, and a
   value other than `OBSERVE_ONLY` or `EXTERNAL_PAPER` is refused.
6. A failure and a block each call the configured alert command once, with the
   message as a single argument, and no shell is involved. No command
   configured means log only.
7. No secret appears in any log line or alert message (test with a settings
   value planted in the environment).
8. The unit files parse (`configparser` with `strict=False`, or
   `systemd-analyze verify` where available), every `OnCalendar=` names
   `America/New_York`, `Persistent=false` is set, and no absolute path from
   your own machine appears.
9. The how-to page builds under `mkdocs build --strict` and is linked from the
   docs navigation.
10. `make check` passes.

## Out of scope

- Arming, rebinding or deploying.
- Setting up the mini PC itself (P2-T1), or choosing a notification service.
- Running anything against a real account in tests.
- Any change to slot times or windows. Those are part of the reviewed schedule
  contract.

## Stop and report

- `HUMAN_REQUIRED` if the month-end refresh cannot reliably finish inside the
  decision window without a schedule change. That is an owner decision, and
  P2-T2 measures it.

## Done when

The PR is merged. The owner installs the kit on the mini PC in P2-T5.
