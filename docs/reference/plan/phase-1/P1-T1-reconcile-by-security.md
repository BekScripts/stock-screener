---
type: reference
title: P1-T1 — Reconcile the book to the broker by security, with quantities
---

# P1-T1 — Reconcile the book to the broker by security, with quantities

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | — |
| **Branch** | `fix/p1-t1-reconcile-by-security` |
| **Size** | Small to medium: one method, its callers, tests |

## Why

The paper runtime reconciles three records before every run: its accounting
book, the broker's positions and the broker's open orders. A run may submit
only when that reconciliation is clean (`may_execute`).

`AlphaTraderPaperOperationsEnvironment.reconcile` decides whether each broker
position is explained by the book. It reads the book as `ledger.state`, but a
`PortfolioLedger` has no `state` (a state comes only from replaying the
ledger), so the book side is always empty. Even when replayed, the book is
keyed by durable identity, a `("COMPANY", n)` tuple, which a ticker lookup can
never match. On 2026-12-01 a probe with one position held on both sides
returned `BREAKS_BLOCKING` and `may_execute: False`.

*Corrected after implementation: the original version of this file blamed only
the ticker lookup; the implementing agent found the missing `state` first.*

So the morning after the first real fill, every holding looks unexplained and
the runtime halts itself. The method also never compares quantities: a book
holding 10 shares and a broker holding 7 would pass if the lookup worked.

No existing test has a non-empty book, which is how this survived.

## What to change

**Reuse before you write.** `execution/external/reconciliation.py` already has a
reviewed position comparison through the mapping, `_position_breaks`, used by
`reconcile_external`. Prefer calling it (exposing it publicly is fine if its
behaviour does not change) over writing a second matcher. If it cannot be
reused, say why in the report.

1. **Match by security, through the bound symbol mapping.** For each broker
   position, resolve its symbol to a durable identity with the environment's
   `SymbolMapping` (`identity_key_for`, `knows_symbol`), and match it to the
   book position under that key.
2. **Compare quantities exactly.** Book and broker quantities are `Decimal`;
   any difference is a break. Fractional quantities are legitimate.
3. **Count every kind of break separately**, and make each one block:
   - a broker position with no mapped identity, or whose identity the book
     does not hold (the existing `unexplained_remote_positions`);
   - a security both hold in different quantities (new:
     `position_quantity_mismatches`);
   - a security the book holds that the broker does not (new:
     `missing_remote_positions`).
4. **Fail closed without a mapping.** If the environment has no mapping and
   either side holds anything, the verdict is `BREAKS_BLOCKING`, with a reason
   that names the missing mapping. An empty book against an empty account
   still reconciles without one, as today.
5. **Give every production construction its mapping.** Every place production
   code builds `AlphaTraderPaperOperationsEnvironment` must pass the runtime's
   bound symbol mapping (`read_symbol_mapping` from the runtime root), where
   one is installed. Today `composition.py` passes it and the `runtime-smoke`
   and `soak arm-v2` paths in `cli.py` do not.
6. **Keep the result additive.** Existing keys keep their names and meanings;
   new keys are added beside them. Update `persist_reconciliation` and the
   CLI output that prints the counts, so the new counts are visible.

## Where to look

- `src/stock_screener/paper_runtime/environment.py`: `reconcile` (about line
  195) and `_accounting_positions` (about line 413).
- `src/stock_screener/portfolio_accounting/state.py`: `PortfolioState.positions`
  is `Mapping[tuple[str, int], PositionState]`.
- `src/stock_screener/portfolio_accounting/positions.py`: `PositionState`,
  which has `identity` and `quantity` and no `symbol`.
- `src/stock_screener/execution/external/models.py`: `ExternalPosition`
  (`symbol`, `quantity`).
- `src/stock_screener/execution/external/symbols.py`: `SymbolMapping`.
- `src/stock_screener/execution/external/reconciliation.py`: `reconcile_external`
  (about line 390) and `_position_breaks`, the reviewed comparison to reuse.
- `src/stock_screener/paper_runtime/composition.py` about line 370, and
  `src/stock_screener/cli.py` about lines 9840 and 10045: the three places the
  environment is built.
- `src/stock_screener/paper_runtime/operator_inputs.py`: `read_symbol_mapping`.
- Readers of the result: `cli.py` near lines 9860 and 10057, and
  `src/stock_screener/soak_verification/`.
- Existing tests: `tests/integration/test_p2_3_1b_runtime_wiring.py`
  (`test_a_clean_account_reconciles_for_the_runtime_epoch`, the `runtime`
  fixture, `FakeAdapter`).

## Acceptance criteria

1. One position held in the book and at the broker, same quantity, mapped:
   `RECONCILED`, `may_execute: True`.
2. Same, but the quantities differ: `BREAKS_BLOCKING`,
   `position_quantity_mismatches: 1`, `may_execute: False`.
3. The book holds a security the broker does not: `BREAKS_BLOCKING`,
   `missing_remote_positions: 1`.
4. The broker holds a symbol the mapping does not know, or a mapped security
   the book does not hold: `BREAKS_BLOCKING`, `unexplained_remote_positions: 1`.
5. No mapping, and either side non-empty: `BREAKS_BLOCKING`, with a reason that
   names the mapping. No mapping, both sides empty: `RECONCILED`.
6. A fractional quantity that matches exactly reconciles.
7. Every production construction of the environment passes the installed
   mapping, shown by a test or by reading the call sites.
8. All existing reconciliation tests pass unchanged, and `make check` passes.

## Tests to add

Integration tests beside the existing runtime-wiring tests, one behaviour each.
Build the book from the real accounting types (`PositionState`, a ledger the
accounting package produces) rather than from `SimpleNamespace`, where that is
reasonable; if it is not, say why in the report. Acceptance criterion 1 must
fail on `origin/main`.

## Out of scope

- Comparing the execution journal (that is P1-T5).
- Comparing cash. Worth doing, but it needs a tolerance nobody has approved.
- Any change to the coordinator's gates, or to what `reconcile_external` and
  `_position_breaks` decide.

## Stop and report

- `ARCHITECTURE_BLOCKED` if the persisted reconciliation report has a versioned
  schema that adding fields would break.
- `TASK_UNCLEAR` if the book does not in fact key positions by
  `("COMPANY", n)` on the real ledger path.

## Done when

The PR is merged, and blocker 1 under *What stands between today and the
first unattended paper rebalance* on the project state page is marked fixed.
