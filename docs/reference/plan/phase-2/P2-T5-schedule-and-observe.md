---
type: reference
title: P2-T5 — Schedule and observe
---

# P2-T5 — Schedule and observe

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | owner + orchestrator |
| **Depends on** | P1-T6, P1-T7, P1-T9, P1-T14, P1-T15, P1-T16, P2-T1, P2-T4 |

1. Install the scheduler kit on the mini PC by following its how-to page (from
   P1-T6), in `OBSERVE_ONLY` mode, and configure the alert command so a
   failure reaches your phone.

   [P2-T8](P2-T8-install-the-digest-and-schedule-the-review.md), the daily
   digest and its review, comes here: after this step, and before the practice
   days in step 3.
2. **First start, with the timers stopped**
   (`sudo systemctl stop alphatrader-tick-*.timer`). A tick that runs while the
   switch is still `KILLED` reopens incidents you have just resolved.
   1. Arm in `OBSERVE_ONLY` mode.
   2. `paper-ops show-incidents`. Send the list to the orchestrator and agree
      each resolution before you make it; then `paper-ops incident resolve
      --id <id> --note "<what was agreed>"` for each.
   3. `paper-ops resume` without `--confirm`, and send the orchestrator its
      output. Then `paper-ops resume --confirm`.
   4. `paper-ops runtime-status`: it must name the operational calendar and list
      the next slots. Send it.
   5. Start the timers again (`sudo systemctl start alphatrader-tick-*.timer`)
      and check `systemctl list-timers`.
3. From 2026-12-14, every trading day, send the orchestrator the tick log, or
   paste `paper-ops status`. The orchestrator checks each session ran clean and
   records it.
4. **Things this rehearsal is the first to test against the real venue.** The
   orchestrator checks each one in the logs and records it:
   - the order-history listing (P1-T5) pages as Alpaca documents, and the
     journal comparison asks about no order individually;
   - the venue's `X-Ratelimit-*` headers are present and read (P1-T13);
   - how long settlement and reconciliation take (F-9), as a baseline;
   - every run that did not complete raised exactly one alert (P1-T16).

**Done when** at least ten consecutive sessions ran clean, with every
incident explained.

**For the 2026-12-31 decision the owner accepted fewer** (2026-12-20). With
P2-T9 still to build, the timers can start on 2026-12-23 at the earliest,
which leaves about five sessions before the go/no-go on 2026-12-30. The
go/no-go weighs how many ran clean, not ten.
