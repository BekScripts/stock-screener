"""P1-T10 — the parts of settlement that need no venue and no book.

Which orders are outstanding, the order a batch's fills are admitted in, and how
far the venue may lead the book on a security while its orders settle.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import pytest

from stock_screener.execution.state_machine import OrderState
from stock_screener.paper_runtime.settlement import (
    OutstandingOrder,
    SettlementBand,
    admission_key,
    outstanding_orders,
    settlement_bands,
)

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class _Identity:
    kind: str
    identity_id: int


@dataclass(frozen=True)
class _Order:
    order_id: str
    identity: _Identity
    side: str
    quantity: Decimal


@dataclass(frozen=True)
class _Status:
    order: _Order
    state: OrderState


@dataclass(frozen=True)
class _Fill:
    fill_id: str
    order_id: str
    effective_at: str


@dataclass
class _Derived:
    statuses: dict[str, _Status]
    pending_fills: tuple[_Fill, ...] = field(default_factory=tuple)


def _order(order_id: str, identity_id: int, side: str = "BUY", quantity: str = "10") -> _Order:
    return _Order(order_id, _Identity("COMPANY", identity_id), side, Decimal(quantity))


def test_a_working_or_partly_filled_order_is_outstanding() -> None:
    derived = _Derived(
        statuses={
            "a": _Status(_order("a", 1), OrderState.ACKNOWLEDGED),
            "b": _Status(_order("b", 2), OrderState.PARTIALLY_FILLED),
            "c": _Status(_order("c", 3), OrderState.FILLED),
            "d": _Status(_order("d", 4), OrderState.EXPIRED),
        }
    )

    assert [row.order_id for row in outstanding_orders(derived)] == ["a", "b"]


def test_a_terminal_order_with_an_unapplied_fill_is_outstanding() -> None:
    # A settlement interrupted between the journal's two writes.
    derived = _Derived(
        statuses={"c": _Status(_order("c", 3), OrderState.FILLED)},
        pending_fills=(_Fill("EXT:1", "c", "2026-11-02T14:35:10Z"),),
    )

    assert [row.order_id for row in outstanding_orders(derived)] == ["c"]


def test_a_band_spans_the_outstanding_buys_and_sells_of_a_security() -> None:
    bands = settlement_bands(
        (
            OutstandingOrder(_order("buy", 1, "BUY", "10"), "ACKNOWLEDGED"),
            OutstandingOrder(_order("sell", 1, "SELL", "4"), "ACKNOWLEDGED"),
            OutstandingOrder(_order("other", 2, "BUY", "7"), "ACKNOWLEDGED"),
        )
    )

    assert bands[("COMPANY", 1)] == SettlementBand(
        lower=Decimal(-4), upper=Decimal(10), order_ids=("buy", "sell")
    )
    assert bands[("COMPANY", 2)].upper == Decimal(7)


@pytest.mark.parametrize(
    ("difference", "admitted"),
    [("0", True), ("10", True), ("-4", True), ("10.000001", False), ("-4.5", False)],
)
def test_a_band_admits_only_what_its_orders_could_explain(difference: str, admitted: bool) -> None:
    band = SettlementBand(lower=Decimal(-4), upper=Decimal(10), order_ids=("x",))

    assert band.admits(Decimal(difference)) is admitted


def test_fills_are_ordered_by_instant_not_by_spelling() -> None:
    # 14:35:20Z is later than 09:35:10-05:00 (14:35:10Z) though it sorts first
    # as text.
    fills: list[Any] = [
        _Fill("EXT:b", "o", "2026-11-02T14:35:20Z"),
        _Fill("EXT:a", "o", "2026-11-02T09:35:10-05:00"),
    ]

    assert [fill.fill_id for fill in sorted(fills, key=admission_key)] == ["EXT:a", "EXT:b"]


def test_fills_at_one_instant_are_ordered_by_execution_id() -> None:
    fills: list[Any] = [
        _Fill("EXT:2", "o", "2026-11-02T14:35:10Z"),
        _Fill("EXT:1", "p", "2026-11-02T14:35:10+00:00"),
    ]

    assert [fill.fill_id for fill in sorted(fills, key=admission_key)] == ["EXT:1", "EXT:2"]
