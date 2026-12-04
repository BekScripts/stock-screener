---
type: how-to
title: Schedule paper operations on the Linux operations machine
---

# Schedule paper operations on the Linux operations machine

This takes the operations machine, a mini PC running Ubuntu Server LTS with
`systemd`, from a fresh clone to an installed, verified schedule. Three timers
start one tick at 09:35, 12:00 and 16:00 New York time on weekdays. Each tick
works out which slot, if any, is open, and runs it:

| Tick | Runs | When |
| --- | --- | --- |
| 09:35 | `paper-ops run-due` (the execution) | only on the session after a month-end decision |
| 12:00 | `paper-ops run-due` (the observation) | every session except a month end |
| 16:00 | `run-daily`, then `paper-ops run-due` (the decision) | only on the last session of the month |

At any other time, on a weekend or on a market holiday, a tick runs nothing.
Sessions and month ends come from the application's operational calendar, and
slot times and windows from the schedule `run-due` uses. Nothing is configured
twice.

!!! warning "Known issue, found 2026-12-04"
    `paper-ops run-due` currently picks its slot from stored benchmark bars
    rather than from the operational calendar, so on most days it finds no
    observation or execution slot open. When that happens the tick does not
    report success. It fails with `run-due ran no such slot`, and the alert
    says so. See [Project state](../reference/PROJECT_STATE.md).

## Before you start

- The repository is cloned on the machine, `make setup` has run, and `uv` is on
  your `PATH`. The runtime and the databases are in place (plan task P2-T1).
- Every command below runs as the unprivileged account that owns the clone.
  You need `sudo` only to install the units.
- The clock is NTP-synchronised. A tick refuses to run anything otherwise:

  ```bash
  timedatectl show -p NTPSynchronized --value   # must print: yes
  sudo timedatectl set-ntp true                 # if it does not
  ```

## 1. Write the operator config file

The tick reads one small TOML file. Put it outside the repository:

```bash
mkdir -p ~/.config/alphatrader
cat > ~/.config/alphatrader/tick.toml <<'EOF'
mode = "OBSERVE_ONLY"
# alert_command = ["/usr/local/bin/alphatrader-alert"]
EOF
```

| Key | Values | When left out |
| --- | --- | --- |
| `mode` | `OBSERVE_ONLY` or `EXTERNAL_PAPER`. Anything else is refused, and the tick runs nothing. | `OBSERVE_ONLY` |
| `alert_command` | The command to run on a failure or a block, as a list of strings. The tick adds the one-line message as a final argument. No shell is involved. | Failures are logged only |

If the file does not exist at all, the tick runs in `OBSERVE_ONLY` and logs
alerts only. A change takes effect at the next tick, with no reload.

## 2. Set up an alert command

The machine has no screen, so failures need to reach your phone. Pick any
service that can be triggered from a command line, and write a small script
that sends its first argument.

**Example only.** This sends through [ntfy](https://ntfy.sh). It is shown
because it is short, not because it is the recommended service:

```sh
sudo tee /usr/local/bin/alphatrader-alert >/dev/null <<'EOF'
#!/bin/sh
# EXAMPLE ONLY: replace with the service you chose.
exec curl -fsS --max-time 30 -H "Title: AlphaTrader" \
  --data-binary "$1" "https://ntfy.sh/<your-unguessable-topic>"
EOF
sudo chmod 755 /usr/local/bin/alphatrader-alert
/usr/local/bin/alphatrader-alert "test alert from the operations machine"
```

A public ntfy topic can be read by anyone who knows its name. Alert messages
have every credential from the application's settings removed, but they do
describe the runtime's state.

Once the test alert reaches your phone, uncomment `alert_command` in the
config file. An alert command that has not finished after 60 seconds is
abandoned, and the tick logs that.

## 3. Check what a tick would do

A dry run prints the plan for an instant and runs nothing:

```bash
cd ~/alpha-trader    # your clone
uv run --frozen python scripts/alphatrader_tick.py --dry-run \
  --config ~/.config/alphatrader/tick.toml --at 2026-12-31T16:00:05-05:00
```

```text
at 2026-12-31T16:00:05-05:00 (mode OBSERVE_ONLY):
  STRATEGY_DECISION slot for 2026-12-31 is open until 16:30
  would run: stock-screener run-daily
  would run: stock-screener paper-ops run-due --mode OBSERVE_ONLY
```

Leave out `--at` to plan for now. `--at` is refused without `--dry-run`, so a
real tick always runs on the real clock.

## 4. Install the units

The units in `scripts/systemd/` are templates. Fill in the placeholders and
copy them into `/etc/systemd/system`:

```bash
cd ~/alpha-trader
USER_NAME=$(id -un)
REPO=$(pwd)
UV=$(command -v uv)
CONFIG=$HOME/.config/alphatrader/tick.toml
LOG_DIR=$HOME/.local/state/alphatrader/tick
for unit in scripts/systemd/alphatrader-tick*; do
  sed -e "s|@USER@|$USER_NAME|g" -e "s|@REPO@|$REPO|g" -e "s|@UV@|$UV|g" \
      -e "s|@CONFIG@|$CONFIG|g" -e "s|@LOG_DIR@|$LOG_DIR|g" "$unit" \
    | sudo tee "/etc/systemd/system/$(basename "$unit")" >/dev/null
done
grep -l '@[A-Z_]*@' /etc/systemd/system/alphatrader-tick* || echo "all placeholders filled"
sudo systemd-analyze verify /etc/systemd/system/alphatrader-tick*
sudo systemctl daemon-reload
sudo systemctl enable --now alphatrader-tick-execution.timer \
  alphatrader-tick-observation.timer alphatrader-tick-decision.timer
```

None of these paths may contain a space or a `|`. Enable the three timers, not
the service: the service runs only when a timer starts it.

A tick missed while the machine was off does not run late when it comes back
(`Persistent=false`). A late run would be refused anyway.

## 5. Check the next fire times

```bash
TZ=America/New_York systemctl list-timers 'alphatrader-tick-*'
```

`NEXT` shows each timer's next fire time. With `TZ` set, the times are in New
York time whatever the machine's own zone is. The timers carry
`America/New_York` themselves, so daylight saving changes are handled by
`systemd`. To see the next few instants of one timer:

```bash
systemd-analyze calendar --iterations=3 'Mon..Fri *-*-* 09:35:00 America/New_York'
```

## 6. Fire one tick by hand

```bash
sudo systemctl start alphatrader-tick.service
journalctl -u alphatrader-tick.service -n 30 --no-pager
```

`start` returns when the tick has finished. Outside a slot, the log ends with
`nothing due: ...` and `tick end, exit 0`. That proves the lock, the clock
check, the config and the logs work, without running anything. If a slot is
open, the tick runs it exactly as a timer would.

## 7. Check that a tick ran

Each tick writes to the journal and to one log file per New York day:

```bash
journalctl -u alphatrader-tick.service --since today --no-pager
tail -n 50 ~/.local/state/alphatrader/tick/tick-$(TZ=America/New_York date +%F).log
systemctl status alphatrader-tick.service     # the last tick's result
```

| Exit | Means | Alert | Look next at |
| --- | --- | --- | --- |
| 0 | Nothing was due, or every step succeeded | none | — |
| 1 | A step failed, or the tick refused to run: unsynchronised clock, refused config, calendar run out (`CALENDAR_EXHAUSTED`), settings that did not load | yes | the dated log |
| 2 | `run-due` refused the run (`BLOCKED` or `STOPPED`). Not retried. | yes, naming the code | `uv run stock-screener paper-ops status` and `paper-ops show-incidents` |
| 3 | Another tick was still running, so this one ran nothing | yes | the earlier tick in the log |

Nothing is retried within a tick. A refused run would only be refused again,
and a repeated decision could race the next one.

## 8. Turn the schedule off

```bash
sudo systemctl disable --now alphatrader-tick-execution.timer \
  alphatrader-tick-observation.timer alphatrader-tick-decision.timer
TZ=America/New_York systemctl list-timers 'alphatrader-tick-*'   # shows none
```

A tick already running finishes. To turn the schedule back on, run the same
`enable --now` command as in step 4. To remove it completely, disable the
timers, delete the four `alphatrader-tick*` files from `/etc/systemd/system`,
and run `sudo systemctl daemon-reload`.

Turning the schedule off stops the ticks and nothing else. It does not disarm or
kill the runtime. Use `paper-ops disarm` or `paper-ops kill` for that.

## Limits

- The operational calendar ends on 2027-03-31. After that date every tick fails
  with `CALENDAR_EXHAUSTED` until the calendar is extended.
- The tick does not run the forward-test capture commands (`prospective
  seal-predecision`, `capture-decision`, `capture-execution-reference`). Their
  reference pages give an order, not clock times.
