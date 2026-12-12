---
type: reference
title: P2-T8 — Install the digest and schedule the review
---

# P2-T8 — Install the digest and schedule the review

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | owner + orchestrator |
| **Depends on** | P2-T1, P2-T7 |

## Owner

On the mini PC, follow `docs/how-to/publish-the-daily-digest.md` (P2-T7):

1. Create the private repository `BekScripts/alphatrader-records`, empty.
2. Create the dedicated SSH key on the mini PC and add its public half as a
   deploy key with write access on that repository only.
3. Clone the records repository on the mini PC, install the digest units and
   enable the timer.
4. Run one digest by hand, and send the orchestrator its output and the link to
   the commit on GitHub.

## Orchestrator

1. Read the first digest and confirm it holds no key and no account id.
2. Write the review checklist: for each weekday, what a healthy digest shows,
   taken from the "healthy day" table in the operator runbook, and what extra
   to check on a decision day and an execution day.
3. Create a scheduled review for every weekday at 17:00 America/New_York that
   reads the newest digest, checks it against the checklist, writes its verdict
   into that day's directory as `REVIEW.md`, and notifies the owner. A digest
   missing for a weekday is itself a finding. On 2026-12-31 and 2027-01-04, add
   a review right after the slot.

The reviewer only reads the digest. It never connects to the mini PC, never
runs a `paper-ops` command and never changes the runtime.

## Done when

The scheduled review has run once against a real digest and the owner has seen
its notification. This must be in place before the practice run in P2-T5.
