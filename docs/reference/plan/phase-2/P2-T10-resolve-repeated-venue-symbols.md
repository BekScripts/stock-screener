---
type: reference
title: P2-T10 — Resolve a venue symbol listed twice
---

# P2-T10 — Resolve a venue symbol listed twice

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | agent |
| **Depends on** | P1-T3 |
| **Branch** | `fix/p2-t10-repeated-venue-symbols` |
| **Size** | Small |
| **Due** | merged by 2026-12-22; it blocks P2-T3 |

## Why

On 2026-12-21 the first staging run on the mini PC stopped:

```text
STOPPED: DEPLOYMENT_VENUE_UNREADABLE: the venue lists ['266CVR018', '829RGT026', 'AGLT', 'AMBR', 'AMID'] more than once. Which asset a symbol routes to is not chosen here
```

`read_venue` in `paper_runtime/deployment_plan.py` reads `GET /v2/assets` with
no filter and refuses any symbol listed twice. It worked in August. A read-only
check on the mini PC the same day found 33,667 assets, 33,402 symbols and 263
symbols listed more than once. 23 of them are tickers scored on 2026-12-15
(ARRY, ASPI, BRBR, CART, CNR, COHR, COR, CZR, …). Each of the eight printed was
one `inactive`, non-tradable row and one `active`, tradable row on the same
exchange: a ticker reused after a delisting, a rename or a re-registration.

Refusing on any repeat now stops every staging. Picking a row silently would
break the rule the refusal protects. The venue routes an order for a symbol to
its active asset, so the active row is the one that answers "which asset does
this symbol route to", and an inactive row answers nothing.

## What to change

1. In `read_venue`, when a symbol appears more than once:
   - **exactly one row has `status` `active`:** keep that row for the symbol;
   - **no row is active:** keep one of them, chosen deterministically (the
     lowest venue asset `id`). It is inactive whichever is kept, so the mapping
     builder treats it as it treats any inactive asset today;
   - **two or more rows are active:** refuse with
     `DEPLOYMENT_VENUE_UNREADABLE`, as today, naming those symbols. That is
     the ambiguity the refusal exists for.
2. Record what was resolved. The manifest gains, beside the instrument list's
   existing evidence, the number of repeated symbols and, for each, the symbol,
   the asset id kept and the asset ids set aside. `REVIEW.md` gains one line
   with the count and the first symbols, so the owner sees it when approving.
   The instrument list's fingerprint stays the fingerprint of everything the
   venue returned, unchanged.
3. Check every other reader of the venue's asset list for the same problem and
   report what you found in the PR. Known readers: the universe scan in
   `api_clients/alpaca.py` asks `status=active` already; the per-symbol lookup
   `GET /v2/assets/{symbol}` in `execution/external/alpaca.py` gets one asset
   from the venue. Change neither unless it can pick the wrong row.
4. Docs: one row in `state/regression-requirements.md`, and a line in the
   deployment-staging part of the operator runbook saying what the new review
   line means.

## Where to look

- `read_venue` and the manifest and review writers in
  `src/stock_screener/paper_runtime/deployment_plan.py`.
- How the mapping builder in `paper_runtime/deployment.py` reads
  `provider_assets`, so the kept row is used exactly as a single row is today.
- The existing staging tests (search the tests for
  `DEPLOYMENT_VENUE_UNREADABLE`).

## Acceptance criteria

1. A symbol listed once is read exactly as before.
2. A symbol listed twice, inactive and active, maps to the active row, and the
   mapping built from it equals the mapping built from a list holding only that
   active row.
3. A symbol listed twice with no active row keeps the row with the lowest id,
   the same one whatever the order the venue returns them in.
4. A symbol listed with two active rows still refuses with
   `DEPLOYMENT_VENUE_UNREADABLE`, naming it.
5. The manifest records every resolved symbol with the id kept and the ids set
   aside, `REVIEW.md` shows the count, and the instrument-list fingerprint is
   unchanged by the resolution.
6. Staging still makes only its two `GET` requests and writes nothing outside
   its output folder (the existing tests keep passing).
7. `make check` passes, and every commit passes on its own.

## Out of scope

- Asking the venue for active assets only. The full list is the evidence the
  staging records, and the August approval was read the same way.
- Any change to the mapping rules, the strategy grant or the install.
- Running staging against the real account. The owner does that in P2-T3.

## Stop and report

- If the mapping builder reads anything from an asset row that differs between
  the active and the inactive row in a way that would change a mapped identity
  other than through `status`, `tradable` and `fractionable`, report it.
- If any other reader of the asset list keeps the last row of a repeated symbol
  and could therefore route or refuse on an inactive one, report it before
  changing it.

## Done when

The PR is merged, and staging on the mini PC writes its review folder.
