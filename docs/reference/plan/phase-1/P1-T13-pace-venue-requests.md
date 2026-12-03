---
type: reference
title: P1-T13 — Pace venue requests under the account rate limit
---

# P1-T13 — Pace venue requests under the account rate limit

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T5 |
| **Branch** | `fix/p1-t13-pace-venue-requests` |
| **Size** | Medium |

## Why

Found in review of P1-T5 (#47) on 2026-12-03.

Alpaca's Trading API allows 200 requests per minute per account, and every call
counts: order submissions, order reads, account, positions and assets. A
response over the limit is HTTP 429. Nothing in the runtime paces its requests.

On `ALPHATRADER_COMPOUNDER_MONTHLY_V2` the first execution (2027-01-04, 09:35 ET)
sends about 183 market orders. Before them come the account, positions and
reconciliation reads. After them come P1-T10's settlement reads and P1-T5's
journal comparison. That is well over 200 requests within the 25-minute
execution window, and most of them in the first minute.

A 429 is not harmless:
- **On a read**, `read_with_retry` retries up to `READ_RETRY_LIMIT = 3` times
  with no backoff by default, so a burst stays over the limit. A failed read
  then blocks reconciliation, which is correct but stops the run.
- **On an order submission**, a 429 is classified ambiguous
  (`TransportOutcome.RATE_LIMITED` in `TransportResponse.is_ambiguous`): the
  venue may or may not have acted. The order becomes an unresolved submission,
  nothing may resend it, and later runs block until it is resolved. One 429 in
  the 09:35 batch can stop the month.

## What to change

1. **One pacer per adapter.** Every request the certified paper transport
   sends goes through a pacer that keeps the account under a configured budget.
   Default it to 180 per minute, leaving room for anything else on the account,
   with a typed setting in `config.py` and `.env.example`. The pacer waits; it
   never drops or reorders a request.
2. **Honour the venue's own count.** Alpaca returns `X-Ratelimit-Limit`,
   `X-Ratelimit-Remaining` and `X-Ratelimit-Reset` on every response. When
   `Remaining` reaches a small floor, wait until `Reset` before the next request.
   A response without the headers is paced by the budget alone.
3. **Reads back off.** On a 429 or a transient failure, `read_with_retry` waits
   before retrying: `Reset` when the response gives it, an increasing delay when
   it does not. Tests keep injecting `sleep`, so they never wait.
4. **Submissions are never retried.** Pacing applies before an order is sent.
   A 429 on an order submission stays ambiguous, exactly as now. The point of
   pacing is that it should not happen.
5. **The execution window still fits.** At the default budget, about 183 orders
   plus the reads around them take a few minutes, well inside the 25-minute
   window. If the planner ever produces more orders than the budget can send
   inside the window, it refuses before sending any, by name, rather than
   sending part of a batch.

## Where to look

- `src/stock_screener/execution/external/transport.py`: the certified
  transport, `TransportOutcome`, `TransportResponse.is_ambiguous`,
  `read_with_retry`, `READ_RETRY_LIMIT`.
- `src/stock_screener/execution/external/alpaca.py`: where the adapter builds
  its transport and reads, and `from_settings`.
- `src/stock_screener/execution/external/submission.py`: the one-mutation,
  never-resend rule. Read it; do not weaken it.
- `src/stock_screener/paper_runtime/submission.py` and `settlement.py`: the
  order loop and the settlement reads.
- `docs/reference/state/do-not-change.md`, before touching anything in
  `execution/`.

## Acceptance criteria

1. With a fake clock and a scripted venue, sending 400 requests through the
   adapter never exceeds the budget in any rolling 60 seconds, and nothing is
   dropped or reordered.
2. A venue reporting `X-Ratelimit-Remaining: 0` with a `Reset` makes the next
   request wait until then.
3. A read answered 429 then 200 succeeds after waiting, and the wait is
   recorded in the read's evidence.
4. An order submission answered 429 is ambiguous and is not resent. This test
   passes unchanged.
5. The P1-T8 cycle, with a batch of at least 200 orders against a venue that
   answers 429 whenever more than 200 requests land in a rolling minute,
   completes with no 429, no unresolved submission, and every fill settled.
   It fails on `main`.
6. A plan that cannot be sent inside the execution window at the configured
   budget is refused before any order is sent.
7. `make check` passes.

## Out of scope

- Raising the account's limit, or batching order submissions. The venue has no
  batch order endpoint.
- Any change to which orders are planned.

## Stop and report

- `ARCHITECTURE_BLOCKED` if pacing cannot be added without changing a certified
  transport contract recorded in `state/frozen-decisions.md`.
- `HUMAN_REQUIRED` if the default budget needs the owner's decision, for
  example because something else uses the same paper account.

## Done when

The PR is merged. The first execution can send its whole batch without tripping
the venue's rate limit.
