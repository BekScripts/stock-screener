---
type: reference
title: P2-T7 — Publish a daily operations digest for review
---

# P2-T7 — Publish a daily operations digest for review

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | agent |
| **Depends on** | P1-T6 |
| **Branch** | `feat/p2-t7-daily-digest` |
| **Size** | Medium |

## Why

The paper runtime records everything it does on the mini PC: decisions,
orders, fills, reconciliations, incidents and a dated tick log. All of it is on
one disk on the owner's home network, so nobody can review it unless the owner
is at home with an SSH session open.

The owner wants a Claude review of every trading day. A scheduled Claude
session runs in the cloud and cannot reach the mini PC, and an agent must not
be installed on the machine that holds the paper keys and can run `paper-ops`.
So the machine **pushes a read-only digest out** to a private repository, and
the reviewer reads the digest there. The reviewer never touches the runtime.

## What to change

1. **A digest script**, `scripts/publish_ops_digest.py` (PEP 723, per the
   scripts skill), run once per weekday after the last slot. Each run:
   - takes the tick's lock file (the same path `alphatrader_tick.py` uses, by
     default `tick.lock` in the tick log directory). If a tick holds it, wait
     up to 10 minutes, then give up, log why and exit non-zero. A digest never
     runs beside a tick;
   - runs, from the repository root through `uv run`, only commands whose
     documentation says they change nothing: `paper-ops status`,
     `paper-ops runtime-status`, `paper-ops show-incidents`, and
     `paper-ops verify-journal` if it is read-only. Check each one in the code
     before using it; see **Stop and report**;
   - copies the New York date's tick log file;
   - exports summaries of the records **created or changed that day** under
     `.operations/runtime/decisions/`, `execution/`, `portfolio/` and
     `reconciliations/`: for a decision, the session, the selected securities
     and target weights; for an execution, each order's symbol, side,
     quantity, status and fill price; for a reconciliation, its verdict and
     each difference it found. Read the records through the application's
     existing readers where they exist rather than parsing files a second way.
     If no reader exists for one kind, copy that record's JSON unchanged;
   - **never writes under `.operations/`, `.evidence/` or any database.** Open
     files read-only. Do not export `.operations/request_audit/`;
   - writes everything to `<records clone>/YYYY/MM/YYYY-MM-DD/` (New York
     date), plus a `SHA256SUMS` file covering that directory;
   - redacts before writing: every secret setting the tick already redacts,
     **plus `ALPACA_PAPER_ACCOUNT_ID`**. Reuse the tick's redaction rather
     than writing a second one;
   - commits that day's directory to the records clone (message
     `digest YYYY-MM-DD`) only if something changed, then `git push`. A rerun
     on the same day replaces that day's directory and makes a new commit;
   - on any failure, including a failed push, calls the same `alert_command`
     from the tick's operator config, once, with a one-line message as a
     single argument and no shell, and exits non-zero. The tick and the
     runtime are never affected by a digest failure.
2. **systemd units** under `scripts/systemd/`: a oneshot
   `alphatrader-digest.service` and an `alphatrader-digest.timer` with
   `OnCalendar=Mon..Fri *-*-* 16:45:00 America/New_York`, following the same
   user-unit choice and placeholders as the tick units, and `Persistent=false`
   as theirs are. This file first allowed `Persistent=true`; see
   [What review changed](#what-review-changed).
3. **A how-to page**, `docs/how-to/publish-the-daily-digest.md`, linked from
   the docs navigation, that takes the owner from nothing to a pushed digest:
   - creating the private repository (`BekScripts/alphatrader-records`) on
     GitHub, empty;
   - creating a dedicated SSH key on the mini PC
     (`ssh-keygen -t ed25519 -f ~/.ssh/alphatrader_records -N ""`), adding its
     public half as a **deploy key with write access on that repository only**,
     and an `~/.ssh/config` host alias that uses it;
   - cloning the records repository on the mini PC;
   - installing and enabling the timer;
   - running one digest by hand, and finding it on GitHub;
   - turning the digest off.

   State plainly that the digest holds no keys and no account id, and that the
   repository must stay private anyway.

## Where to look

- `scripts/alphatrader_tick.py`: the lock, the operator config, the
  `alert_command` call, the redaction and the log path. Reuse, do not copy.
- `scripts/systemd/`: the tick units, for the conventions to follow.
- `docs/how-to/operate-paper-trading.md`: what each record is and where it
  lives; the "healthy day" table the reviewer will check against.
- `src/stock_screener/cli.py`: the `paper-ops` read commands.
- `.agents/skills/scripts/SKILL.md`, `.agents/skills/observability/SKILL.md`.

## Acceptance criteria

1. With a planted secret and a planted account id in the environment, and both
   values inside a fake tick log and a fake record, neither appears anywhere in
   the written digest.
2. A digest run against a fake operations root leaves every file under it
   byte-identical, and creates nothing under it (test by hashing the tree
   before and after).
3. A held tick lock makes the digest wait, and give up with a non-zero exit
   after the timeout (the timeout is injected in tests).
4. Only records created or changed on the digest's New York date are exported,
   and `request_audit/` is never exported.
5. A second run on the same day with nothing new makes no commit; with
   something new it replaces the day's directory and commits.
6. A failed command, a failed export and a failed push each call the alert
   command once, with the message as a single argument and no shell, and exit
   non-zero. No alert command configured means log only.
7. `SHA256SUMS` matches the files written.
8. The unit files parse, `OnCalendar=` names `America/New_York`, and no
   absolute path from your own machine appears.
9. The how-to page builds under `mkdocs build --strict` and is in the
   navigation.
10. `make check` passes. No test touches the network or a real repository
    remote: use a local bare repository as the push target.

## Out of scope

- Installing anything on the mini PC, creating the repository or the deploy
  key. The owner does that in P2-T8.
- The reviewer itself. The orchestrator sets up the scheduled review in P2-T8.
- Backups. The digest is a review copy, not a backup, and must not be
  presented as one.
- Any change to the tick script's behaviour, the slots, or the runtime.

## Stop and report

- If any of the `paper-ops` commands above writes anything (a record, a lock,
  a log under `.operations/`), do not call it. Report which one and what it
  writes.
- If a record kind can only be summarised by reimplementing its parsing,
  report it instead of writing a second parser; copying the JSON unchanged is
  the fallback.

## Done when

The PR is merged. The owner installs it on the mini PC in P2-T8.

Merged as #63 on 2026-12-12.

## What review changed

Two things this file and P2-T8 got wrong were found reviewing #63.

- **A late digest can cost a slot.** This file allowed `Persistent=true` on the
  grounds that a late digest harms nothing. The digest holds the tick's lock
  while it reads, and the tick does not wait for that lock: it exits 3 and runs
  nothing for its slot. A digest started at a slot time, by a late timer or by
  hand, therefore costs that slot. The timer is `Persistent=false`, and the
  how-to warns against a hand run just before a slot.
- **The records repository has one writer.** The digest pushes without
  fetching, so a commit pushed to `main` from anywhere else makes every later
  digest push fail. P2-T8 had the reviewer commit into `main`; it now writes to
  a branch of its own.

Left as follow-ups in the [plan index](../index.md): F-19 (a display ticker
beside `COMPANY:<id>`) and F-20 (two small gaps in the export and its tests).
