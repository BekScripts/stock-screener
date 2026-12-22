---
type: reference
title: P2-T8 — Install the digest and schedule the review
---

# P2-T8 — Install the digest and schedule the review

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | owner + orchestrator |
| **Depends on** | P2-T1, P2-T7, step 1 of P2-T5 |

Do this after step 1 of P2-T5 and before its practice run. The digest uses the
tick's config file, log directory and lock, so the scheduler kit and the alert
command have to be installed first.

## Owner

On the mini PC, follow `docs/how-to/publish-the-daily-digest.md` (P2-T7). Where
that page says `~/alpha-trader`, the clone on the mini PC is `~/stock-screener`.

1. Bring the clone to current `main`, which holds the digest script:
   `cd ~/stock-screener && git pull --ff-only origin main`. Agree it with the
   orchestrator first: the runbook allows no pull on the operations machine
   without that.
2. Create the private repository `BekScripts/alphatrader-records`, empty.
3. Create the dedicated SSH key on the mini PC and add its public half as a
   deploy key with write access on that repository only.
4. Clone the records repository on the mini PC, install the digest units and
   enable the timer.
5. Run one digest by hand, and send the orchestrator its output and the link to
   the commit on GitHub. If no tick has run that day, the run ends `exit 1`
   naming the missing tick log. That is expected, and the digest is still
   pushed.

## Orchestrator

1. Read the first digest and confirm it holds no key and no account id.
2. Write the review checklist: for each weekday, what a healthy digest shows,
   taken from the "healthy day" table in the operator runbook, and what extra
   to check on a decision day and an execution day.
3. Create a scheduled review for every weekday at 17:00 America/New_York that
   reads the newest digest on `main`, checks it against the checklist, records
   its verdict as described below, and notifies the owner. A digest missing for
   a weekday is itself a finding. On 2026-12-31 and 2027-01-04, add a review
   right after the slot.

**The reviewer never pushes to `main` of the records repository.** The mini PC
is the only writer of `main`. The digest pushes without fetching, so one commit
from anywhere else makes every later digest push fail until the clone is
repaired by hand (found reviewing #63; the how-to gives the repair).

**The verdict is a GitHub issue in the records repository** (the owner's
choice, 2026-12-21: issues read best on a phone). One issue per reviewed
weekday, titled `YYYY-MM-DD: healthy` or `YYYY-MM-DD: N findings`, with the
checklist result and a link to that day's digest folder. A healthy day's issue
is closed by the reviewer; an issue with findings stays open until the owner
closes it. An issue is not a commit, so it cannot break the digest's push.

The reviewer only reads the digest. It never connects to the mini PC, never
runs a `paper-ops` command and never changes the runtime.

## Done when

The scheduled review has run once against a real digest and the owner has seen
its notification. This must be in place before the practice run in P2-T5.
