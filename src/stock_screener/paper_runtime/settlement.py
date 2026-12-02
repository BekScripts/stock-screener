"""Which of the runtime's orders still owe the book their fills.

The submission authority sends a batch of market orders and the venue fills
them on its own clock. Two facts make admitting those fills one order at a
time, as they are read, unsafe:

- **Fills from different orders interleave in time.** The book and the
  execution journal are both ordered by when an event took effect, and refuse
  one that would land before the last they hold. Admitting all of order 1's
  fills and then order 2's turns order 2's earlier fill into a regression.
- **A fill can be reported after the read that looked for it.** A market order
  that fills a second later, or the rest of a partial fill, is never seen by a
  single read made right after the last order is sent.

So a batch is settled as a whole (`RUNTIME_FILL_SETTLEMENT_V1`): nothing of it
is admitted until every one of its orders is terminal at the venue and the
venue's executions account for every share it reports filled. Then all of the
batch's fills are admitted in execution-time order across orders, ties broken
by the venue's execution id. Until then the batch is *outstanding*, and any run
— the execution run itself, or a later one — may complete it. No run waits for
it, so no polling interval or timeout is involved.

This module holds the parts that need no venue and no book: which orders are
outstanding, the order fills are admitted in, and how far each security's
venue position may legitimately differ from the book while its orders settle.
The settlement itself is `RuntimeSubmissionAuthority.settle`, which owns the
adapter, the fee declaration and the journals.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from stock_screener.execution import ExecutionFill

__all__ = [
    "SETTLEMENT_VERSION",
    "OutstandingOrder",
    "SettlementBand",
    "SettlementOutcome",
    "admission_key",
    "outstanding_orders",
    "settlement_bands",
]

#: The settlement contract.
SETTLEMENT_VERSION = "RUNTIME_FILL_SETTLEMENT_V1"


@dataclass(frozen=True)
class OutstandingOrder:
    """An order whose fills the book does not yet fully hold.

    Attributes:
        order: The local order, as the execution journal created it.
        state: Its state in the execution journal.
    """

    order: Any
    state: str

    @property
    def order_id(self) -> str:
        """The local order id."""
        return str(self.order.order_id)

    @property
    def key(self) -> tuple[str, int]:
        """The security, as the book keys its positions."""
        return (str(self.order.identity.kind), int(self.order.identity.identity_id))


@dataclass(frozen=True)
class SettlementBand:
    """How far the venue may lead the book on one security while orders settle.

    The book holds none of an outstanding batch until it settles, so the venue
    can be ahead of it by anything from nothing to the whole of the
    outstanding quantity: up for buys, down for sells.

    Attributes:
        lower: The most the venue may hold *less* than the book, as a negative
            number — the outstanding sells.
        upper: The most the venue may hold *more* than the book — the
            outstanding buys.
        order_ids: The outstanding orders on this security.
    """

    lower: Decimal
    upper: Decimal
    order_ids: tuple[str, ...]

    def admits(self, difference: Decimal) -> bool:
        """Whether a venue-minus-book difference is explained by these orders.

        Args:
            difference: The venue's quantity less the book's.

        Returns:
            True when it lies within the band.
        """
        return self.lower <= difference <= self.upper


@dataclass(frozen=True)
class SettlementOutcome:
    """What one settlement pass did.

    Attributes:
        settled: True when no order is outstanding afterwards.
        admitted: Fills newly written to the book.
        presented: Fills presented to admission, including ones the book
            already held.
        pending: `(order_id, why)` for every order that kept the batch open.
        detail: A sanitised note.
    """

    settled: bool
    admitted: int = 0
    presented: int = 0
    pending: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    detail: str = ""

    def as_json(self) -> dict[str, Any]:
        """Return the outcome as a JSON-safe mapping."""
        return {
            "version": SETTLEMENT_VERSION,
            "settled": self.settled,
            "admitted": self.admitted,
            "presented": self.presented,
            "pending": [{"order_id": order, "why": why} for order, why in self.pending],
            "detail": self.detail,
        }


def outstanding_orders(derived: Any) -> tuple[OutstandingOrder, ...]:
    """The orders the execution journal says have not settled into the book.

    An order is outstanding when its journal state is not terminal, or when
    the journal holds a fill of it that never reached the book. The second
    case is a settlement interrupted between the two writes.

    Args:
        derived: The journal's derived `OrderLedger`.

    Returns:
        The outstanding orders, in journal order.
    """
    from stock_screener.execution.state_machine import TERMINAL_STATES

    unapplied = {fill.order_id for fill in derived.pending_fills}
    return tuple(
        OutstandingOrder(order=status.order, state=str(status.state))
        for order_id, status in derived.statuses.items()
        if status.state not in TERMINAL_STATES or order_id in unapplied
    )


def settlement_bands(
    outstanding: tuple[OutstandingOrder, ...],
) -> dict[tuple[str, int], SettlementBand]:
    """Per security, how far the venue may lead the book while orders settle.

    Args:
        outstanding: The outstanding orders.

    Returns:
        A band for every security an outstanding order trades.
    """
    lower: dict[tuple[str, int], Decimal] = {}
    upper: dict[tuple[str, int], Decimal] = {}
    orders: dict[tuple[str, int], list[str]] = {}
    for row in outstanding:
        quantity = Decimal(row.order.quantity)
        if str(row.order.side).upper() == "SELL":
            lower[row.key] = lower.get(row.key, Decimal(0)) - quantity
        else:
            upper[row.key] = upper.get(row.key, Decimal(0)) + quantity
        orders.setdefault(row.key, []).append(row.order_id)
    return {
        key: SettlementBand(
            lower=lower.get(key, Decimal(0)),
            upper=upper.get(key, Decimal(0)),
            order_ids=tuple(sorted(ids)),
        )
        for key, ids in orders.items()
    }


def admission_key(fill: ExecutionFill) -> tuple[datetime, str]:
    """The order fills are admitted in: execution time, then execution id.

    Compared as instants rather than strings, so two venues' spellings of the
    same moment cannot sort apart.

    Args:
        fill: The fill.

    Returns:
        The sort key.

    Raises:
        ValueError: If the fill's time is not ISO 8601. The caller refuses the
            batch: a fill whose time cannot be read cannot be put in order.
    """
    return (datetime.fromisoformat(fill.effective_at), str(fill.fill_id))
