---
type: how-to
title: Publish the daily operations digest
---

# Publish the daily operations digest

This sets up the operations machine, the mini PC, to push a read-only digest of
each weekday's paper operations to a private GitHub repository,
`BekScripts/alphatrader-records`. A reviewer reads the digest there and never
connects to the mini PC.

The digest runs at 16:45 New York time on weekdays, after the last slot. It
waits for a running tick to finish, then reads the day without changing it:

- the output of `paper-ops status`, `runtime-status`, `show-incidents` and
  `verify-journal`, the four commands that only read;
- the day's tick log;
- summaries of the decisions, orders and accounting records written or changed
  that day, and a copy of each reconciliation report written that day.

It commits them to `YYYY/MM/YYYY-MM-DD/` in the records repository and pushes.
It never writes under `.operations/`, `.evidence/` or a database, and it never
reads `.operations/request_audit/`.

!!! warning "Keep the records repository private"

    The digest holds no key and no account id: every secret the tick redacts,
    and `ALPACA_PAPER_ACCOUNT_ID` as well, is replaced by `[REDACTED]` before
    anything is written. It still describes the paper account's positions and
    orders day by day. The repository must stay private.

The digest is a copy for review. It is not a backup of the runtime: it holds
summaries of one day's changes, not the records a runtime could be restored
from.

## Before you start

- The tick is installed and working: see
  [Schedule paper operations](schedule-paper-operations.md). The digest uses
  the tick's config file for its `alert_command`, and the tick's log directory
  and lock file.
- Every command below runs on the mini PC, as the unprivileged account that
  owns the repository clone, unless it says otherwise. You need `sudo` only to
  install the units.

## 1. Create the private repository

On GitHub, from any machine, signed in as `BekScripts`:

1. Open <https://github.com/new>.
2. Name it `alphatrader-records` and choose **Private**.
3. Leave it **empty**: no README, no `.gitignore` and no licence.
4. Select **Create repository**.

## 2. Create a deploy key on the mini PC

A deploy key gives this one machine write access to this one repository, and
nothing else on GitHub. Create a key used for nothing else:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/alphatrader_records -N "" -C "alphatrader digest"
cat ~/.ssh/alphatrader_records.pub
```

The key has no passphrase because the digest runs unattended. Only its public
half, the `.pub` file, leaves the machine.

On GitHub, open the repository's **Settings → Deploy keys → Add deploy key**:

1. Title: `mini PC digest`.
2. Key: paste the `.pub` line printed above.
3. Tick **Allow write access**. The digest pushes, so it needs it.
4. Select **Add key**.

Add it to this repository only. Do not add it to your account's SSH keys: there
it would open every repository you can reach.

## 3. Add an SSH host alias

Tell SSH to use that key, and only that key, for the records repository. Add
this to `~/.ssh/config`, creating the file if it does not exist:

```text
Host github-alphatrader-records
    HostName github.com
    User git
    IdentityFile ~/.ssh/alphatrader_records
    IdentitiesOnly yes
```

Then connect once, so SSH records GitHub's host key while you are there to
accept it. The timer cannot answer that question:

```bash
chmod 600 ~/.ssh/config
ssh -T git@github-alphatrader-records
```

Accept the host key when asked. GitHub answers
`Hi BekScripts/alphatrader-records! You've successfully authenticated, but
GitHub does not provide shell access.` and exits 1, which is expected. Any
other answer means the deploy key is not in place yet.

## 4. Clone the records repository

```bash
git clone git@github-alphatrader-records:BekScripts/alphatrader-records.git ~/alphatrader-records
git -C ~/alphatrader-records symbolic-ref HEAD refs/heads/main
git -C ~/alphatrader-records config user.name "AlphaTrader digest"
git -C ~/alphatrader-records config user.email "<an address of your choice>"
```

Git prints `You appear to have cloned an empty repository.` That is expected:
the first digest creates the `main` branch. Set the name and address in the
clone itself, so the digest can commit whatever the account's global git
configuration says.

Clone it outside the AlphaTrader repository. The digest refuses a records clone
inside the repository or the operations root, so it can never write into
either.

## 5. Install the units

The units in `scripts/systemd/` are templates. Fill in the placeholders and copy
them into `/etc/systemd/system`. Use the same values as for the tick:

```bash
cd ~/alpha-trader
USER_NAME=$(id -un)
REPO=$(pwd)
UV=$(command -v uv)
CONFIG=$HOME/.config/alphatrader/tick.toml
LOG_DIR=$HOME/.local/state/alphatrader/tick
RECORDS=$HOME/alphatrader-records
for unit in scripts/systemd/alphatrader-digest*; do
  sed -e "s|@USER@|$USER_NAME|g" -e "s|@REPO@|$REPO|g" -e "s|@UV@|$UV|g" \
      -e "s|@CONFIG@|$CONFIG|g" -e "s|@LOG_DIR@|$LOG_DIR|g" \
      -e "s|@RECORDS@|$RECORDS|g" "$unit" \
    | sudo tee "/etc/systemd/system/$(basename "$unit")" >/dev/null
done
grep -l '@[A-Z_]*@' /etc/systemd/system/alphatrader-digest* || echo "all placeholders filled"
sudo systemd-analyze verify /etc/systemd/system/alphatrader-digest*
sudo systemctl daemon-reload
sudo systemctl enable --now alphatrader-digest.timer
TZ=America/New_York systemctl list-timers 'alphatrader-digest*'
```

None of these paths may contain a space or a `|`. Enable the timer, not the
service. `NEXT` shows 16:45 on the next weekday, New York time.

A digest missed while the machine was off does not run late when it comes back
(`Persistent=false`), so that day has no digest. You can start one by hand the
same day, as in step 6; a digest started on a later day is dated that later
day, not the day it missed.

## 6. Run one digest by hand

```bash
sudo systemctl start alphatrader-digest.service
journalctl -u alphatrader-digest.service -n 30 --no-pager
```

!!! warning "Not just before a slot"

    Do not start a digest by hand in the few minutes before 09:35, 12:00 or
    16:00 New York time. The digest holds the tick's lock while it reads. A
    tick that starts then finds the lock held, runs nothing for its slot,
    exits 3 and alerts, and that slot is not run again.

`start` returns when the digest has finished. The log ends with `pushed` and
`digest end, exit 0`. The same lines are in
`~/.local/state/alphatrader/tick/digest-YYYY-MM-DD.log`, beside the tick's log.

A hand run on a day with no tick log yet ends `exit 1` instead, and that is
expected. It happens before the tick timers are started, on a weekend, and on
a weekday before the 09:35 tick. A missing tick log is a failure because on a
scheduled weekday it means the ticks did not run. The digest is still written
and pushed. It holds a `FAILURES.txt` reading `no tick log for YYYY-MM-DD at
...`, and the alert command is called once with the same message. Any other
line in `FAILURES.txt` is a real failure.

Find the digest on GitHub, under
<https://github.com/BekScripts/alphatrader-records/commits/main>: a commit
named `digest YYYY-MM-DD`, adding the directory `YYYY/MM/YYYY-MM-DD/`.

A second run on the same day replaces that day's directory. If nothing changed,
it makes no commit. Every run pushes, so a push that failed is retried by the
next run.

!!! warning "The mini PC is the only writer of `main`"

    Nothing else may push to `main` of the records repository: not you, not
    the reviewer, not a GitHub edit. The digest pushes without fetching first.
    Once `main` holds a commit the mini PC does not have, every push is
    rejected (`! [rejected] HEAD -> main (fetch first)`), and every digest
    alerts and exits 1 until you recover. To recover, on the mini PC:

    ```bash
    git -C ~/alphatrader-records pull --rebase origin main
    sudo systemctl start alphatrader-digest.service
    ```

    Mind the warning above about slot times before starting the digest.

## What a digest holds

| File | What it is |
| --- | --- |
| `paper-ops-status.txt` | `paper-ops status`: mode, armed, kill state, last run, open incidents |
| `paper-ops-runtime-status.txt` | `paper-ops runtime-status`: binding, ledgers, last decision, pending execution, next slots |
| `paper-ops-show-incidents.txt` | `paper-ops show-incidents`: the open incidents |
| `paper-ops-verify-journal.txt` | `paper-ops verify-journal`: whether the run journal's chain and anchor verify |
| `tick.log` | the day's tick log, `tick-YYYY-MM-DD.log` |
| `decisions.json` | each decision written or advanced that day: its session, status, execution session, selected securities with their target weights, and exits |
| `executions.json` | each order the execution journal recorded anything for that day, as it now stands: security, side, quantity, status, filled quantity and fill price |
| `portfolio.json` | each accounting ledger record written that day |
| `reconciliations/<run>.json` | each reconciliation report written that day, unchanged: its verdict and every difference it found |
| `changed-files.txt` | every file changed that day under `runtime/decisions`, `execution`, `portfolio` and `reconciliations` |
| `FAILURES.txt` | only when something failed: one line per failure |
| `SHA256SUMS` | a checksum of every other file, in `sha256sum` format |

Each command transcript starts with the command and ends with `exit <code>`.
Securities appear as their durable identity, `COMPANY:<id>`, in both the
decisions and the orders: the execution journal does not keep tickers.

"That day" is the New York date of each file's last modification. A decision
taken one day and executed the next appears on both days, each time as it
stood.

## When a digest fails

| Exit | Means | Alert |
| --- | --- | --- |
| 0 | the digest was written and pushed | none |
| 1 | something failed: a command exited non-zero, an export was refused, the tick log is missing, the commit or push failed, the config was refused, or the settings did not load | yes, once, naming the first failure |
| 3 | a tick held the lock for ten minutes, so no digest was taken | yes |

A failure does not stop the rest of the digest. A failed command's output is
still published, and `FAILURES.txt` lists what went wrong. Settings that do not
load are the exception: the secrets are then unknown, so nothing is published.

The alert goes to the tick's `alert_command`, as one argument, with no shell.
With no `alert_command` configured, a failure is only logged. A digest failure
never affects the tick or the runtime. The one way a digest can affect a tick
is by running at a slot time: the tick then finds the lock held and runs
nothing for that slot. The 16:45 timer is clear of every slot, and a missed
digest never fires late, so only a digest started by hand can do that.

## Turn the digest off

```bash
sudo systemctl disable --now alphatrader-digest.timer
TZ=America/New_York systemctl list-timers 'alphatrader-digest*'   # shows none
```

A digest already running finishes. To remove it completely, also delete the two
`alphatrader-digest*` files from `/etc/systemd/system` and run
`sudo systemctl daemon-reload`.

To stop the machine pushing anywhere, delete the deploy key under the
repository's **Settings → Deploy keys**, then remove `~/.ssh/alphatrader_records`
and its `.pub` file from the mini PC.

Turning the digest off changes nothing about the tick or the runtime.
