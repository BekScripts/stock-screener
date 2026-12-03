"""P1-T5 — the journal comparison's venue reads stay few as the journal grows.

The comparison first asked the venue about every order the execution journal
holds, one request each, on every reconciliation. The journal never forgets an
order, so the count grew with every rebalance against an account limit of 200
requests a minute. It now lists the order history since the bootstrap epoch,
500 orders a page, and asks about an order by itself only when the listing
gives no single answer for it.

Two halves: the adapter's paging over a scripted transport, and the comparison
over a real, anchored execution journal of 600 orders. No test here reaches a
network, a runtime root or a broker.
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any

import pytest

from stock_screener.execution import (
    GENESIS_HASH,
    Code,
    ExecutionError,
    ExecutionEventType,
    ExecutionJournal,
    ExecutionJournalHeadAnchor,
    ExecutionStore,
    JournalRecord,
    Order,
    OrderAcknowledgedEvent,
    OrderCreatedEvent,
    OrderSide,
    OrderSubmittedEvent,
    chain_link,
    order_state_fingerprint,
)
from stock_screener.execution.external import (
    ORDER_HISTORY_PAGE_SIZE,
    ORDERS_PATH,
    AlpacaPaperAdapter,
    BrokerCapabilities,
    BrokerEnvironment,
    BrokerResponse,
    ExternalBrokerAccountBinding,
    FakeTransport,
    RequestMethod,
    SubmissionIntentLog,
    SymbolMapping,
    TransportOutcome,
    VenueSymbol,
    client_order_id_for,
    prove_paper_environment,
)
from stock_screener.paper_runtime.journal_comparison import compare_journal
from stock_screener.portfolio_risk import SecurityIdentity

if TYPE_CHECKING:
    from pathlib import Path

    from stock_screener.paper_runtime.journal_comparison import JournalComparison

pytestmark = pytest.mark.integration

EPOCH = "2026-10-10T13:30:00+00:00"
OCCURRED = "2026-11-02T14:35:00+00:00"
PLAN = "plan-p1-t5"
BY_CLIENT_ID = f"{ORDERS_PATH}:by_client_order_id"


# --------------------------------------------------------------------------- #
# harness
# --------------------------------------------------------------------------- #


def adapter(transport: FakeTransport) -> AlpacaPaperAdapter:
    """An adapter over a proven paper binding and a scripted transport."""
    proof = prove_paper_environment(
        environment=BrokerEnvironment.PAPER,
        base_url="https://paper-api.alpaca.markets",
        key_id="PKTESTKEY01",
    )
    binding = ExternalBrokerAccountBinding.paper(
        provider="ALPACA",
        account_id="paper-account-1",
        proof=proof,
        capabilities=BrokerCapabilities(),
    )
    mapping = SymbolMapping.of([VenueSymbol(kind="COMPANY", identity_id=1, symbol="S0001")])
    return AlpacaPaperAdapter(transport=transport, binding=binding, mapping=mapping)


def answered(body: Any, *, status: int = 200) -> BrokerResponse:
    """A provider reply."""
    return BrokerResponse(outcome=TransportOutcome.ANSWERED, status_code=status, body=body)


def order_id_at(index: int) -> str:
    """The local order id of the `index`th journaled order."""
    return f"ORD-{index:04d}"


def venue_row(index: int, *, status: str = "accepted", filled: str = "0") -> dict[str, Any]:
    """The venue's record of the `index`th order, a working order for one share."""
    return {
        "id": f"remote-{index:04d}",
        "client_order_id": client_order_id_for(
            order_id_at(index), limit=BrokerCapabilities().client_order_id_limit
        ),
        "symbol": f"S{index:04d}",
        "side": "buy",
        "qty": "1",
        "filled_qty": filled,
        "status": status,
        "type": "market",
        "time_in_force": "day",
    }


def journal_of(root: Path, count: int) -> ExecutionStore:
    """An anchored execution journal of `count` orders the venue acknowledged.

    The records are chained here rather than through `ExecutionJournal.append`,
    which replays the whole journal to validate each event: quadratic over the
    1,800 events 600 orders take. Loading the store still verifies every link
    and replays every transition, and the anchor witnesses the derived state.
    """
    records: list[JournalRecord] = []
    previous = GENESIS_HASH
    for index in range(1, count + 1):
        order_id = order_id_at(index)
        order = Order(
            order_id=order_id,
            execution_plan_id=PLAN,
            authorization_fingerprint="f" * 64,
            identity=SecurityIdentity(kind="COMPANY", identity_id=index, symbol=f"S{index:04d}"),
            side=OrderSide.BUY,
            quantity=Decimal(1),
        )
        envelope = {"order_id": order_id, "execution_plan_id": PLAN, "occurred_at": OCCURRED}
        events = (
            OrderCreatedEvent(
                event_id=f"{order_id}-created",
                event_type=ExecutionEventType.ORDER_CREATED,
                order=order,
                **envelope,
            ),
            OrderSubmittedEvent(
                event_id=f"{order_id}-submitted",
                event_type=ExecutionEventType.ORDER_SUBMITTED,
                **envelope,
            ),
            OrderAcknowledgedEvent(
                event_id=f"{order_id}-acknowledged",
                event_type=ExecutionEventType.ORDER_ACKNOWLEDGED,
                **envelope,
            ),
        )
        for event in events:
            sequence = len(records) + 1
            fingerprint = event.fingerprint()
            record_hash = chain_link(
                sequence=sequence,
                event_fingerprint=fingerprint,
                previous_hash=previous,
                event_type=str(event.event_type),
            )
            records.append(
                JournalRecord(
                    sequence=sequence,
                    event=event,
                    event_fingerprint=fingerprint,
                    previous_hash=previous,
                    record_hash=record_hash,
                )
            )
            previous = record_hash
    store = ExecutionStore(root / "execution", generation="runtime-generation-1")
    store.ensure_generation()
    for record in records:
        store.append_record(record)
    store.write_anchor(
        ExecutionJournalHeadAnchor(
            journal_generation=store.generation,
            sequence=len(records),
            journal_head_hash=previous,
            order_state_fingerprint=order_state_fingerprint(
                ExecutionJournal(records=records).derive()
            ),
        )
    )
    return store


def compare(root: Path, store: ExecutionStore, transport: FakeTransport) -> JournalComparison:
    """The runtime's journal comparison, with nothing in the intent log."""
    return compare_journal(
        store=store,
        intent_log=SubmissionIntentLog(root / "submissions"),
        adapter=adapter(transport),
        epoch=EPOCH,
    )


def singles(transport: FakeTransport) -> list[dict[str, Any]]:
    """The single-order reads made."""
    return [call for call in transport.calls if call["path"] == BY_CLIENT_ID]


# --------------------------------------------------------------------------- #
# the adapter pages the history
# --------------------------------------------------------------------------- #


def test_the_history_is_asked_for_oldest_first_from_the_moment_at_the_largest_page() -> None:
    transport = FakeTransport()
    transport.script(RequestMethod.GET, ORDERS_PATH, answered([venue_row(1)]))

    listed = adapter(transport).orders_submitted_after(EPOCH)

    assert [order.remote_order_id for order in listed] == ["remote-0001"]
    assert [call["params"] for call in transport.calls] == [
        {"status": "all", "direction": "asc", "limit": "500", "after": EPOCH}
    ]


def test_a_full_page_is_followed_by_the_page_after_its_last_order_and_no_timestamp() -> None:
    transport = FakeTransport()
    transport.script(
        RequestMethod.GET,
        ORDERS_PATH,
        answered([venue_row(1), venue_row(2)]),
        answered([venue_row(3)]),
    )

    listed = adapter(transport).orders_submitted_after(EPOCH, page_size=2)

    assert [order.remote_order_id for order in listed] == [
        "remote-0001",
        "remote-0002",
        "remote-0003",
    ]
    assert transport.calls[1]["params"] == {
        "status": "all",
        "direction": "asc",
        "limit": "2",
        "after_order_id": "remote-0002",
    }


def test_a_page_shorter_than_the_limit_is_the_last() -> None:
    transport = FakeTransport()
    transport.script(RequestMethod.GET, ORDERS_PATH, answered([venue_row(1)]))

    adapter(transport).orders_submitted_after(EPOCH, page_size=2)

    assert len(transport.calls) == 1


def test_a_history_filling_its_last_page_ends_on_the_empty_page_after_it() -> None:
    transport = FakeTransport()
    transport.script(
        RequestMethod.GET, ORDERS_PATH, answered([venue_row(1), venue_row(2)]), answered([])
    )

    listed = adapter(transport).orders_submitted_after(EPOCH, page_size=2)

    assert len(listed) == 2
    assert len(transport.calls) == 2


def test_an_order_two_pages_both_carry_is_returned_as_listed() -> None:
    transport = FakeTransport()
    transport.script(
        RequestMethod.GET,
        ORDERS_PATH,
        answered([venue_row(1), venue_row(2)]),
        answered([venue_row(2), venue_row(3)]),
        answered([]),
    )

    listed = adapter(transport).orders_submitted_after(EPOCH, page_size=2)

    assert [order.remote_order_id for order in listed] == [
        "remote-0001",
        "remote-0002",
        "remote-0002",
        "remote-0003",
    ]
    assert transport.calls[2]["params"]["after_order_id"] == "remote-0003"


def test_a_full_page_that_gives_no_new_cursor_is_refused_rather_than_read_again() -> None:
    transport = FakeTransport()
    transport.script(
        RequestMethod.GET,
        ORDERS_PATH,
        answered([venue_row(1), venue_row(2)]),
        answered([venue_row(1), venue_row(2)]),
    )

    with pytest.raises(ExecutionError, match="gives no new cursor") as raised:
        adapter(transport).orders_submitted_after(EPOCH, page_size=2)

    assert raised.value.code == Code.REMOTE_STATE_UNKNOWN
    assert len(transport.calls) == 2


def test_a_full_page_whose_last_order_has_no_id_is_refused() -> None:
    transport = FakeTransport()
    transport.script(
        RequestMethod.GET, ORDERS_PATH, answered([venue_row(1), {**venue_row(2), "id": ""}])
    )

    with pytest.raises(ExecutionError, match="gives no new cursor"):
        adapter(transport).orders_submitted_after(EPOCH, page_size=2)


def test_a_page_that_cannot_be_read_is_refused_not_taken_as_the_end() -> None:
    transport = FakeTransport()
    transport.script(
        RequestMethod.GET,
        ORDERS_PATH,
        answered([venue_row(1), venue_row(2)]),
        *(answered({"message": "too many requests"}, status=429),) * 3,
    )

    with pytest.raises(ExecutionError, match="page 2 of the order history could not be read"):
        adapter(transport).orders_submitted_after(EPOCH, page_size=2)


@pytest.mark.parametrize("body", [{"orders": []}, None, [venue_row(1), "remote-0002"]])
def test_a_page_that_is_not_a_list_of_orders_is_refused(body: Any) -> None:
    transport = FakeTransport()
    transport.script(RequestMethod.GET, ORDERS_PATH, answered(body))

    with pytest.raises(ExecutionError, match="is not a list of orders"):
        adapter(transport).orders_submitted_after(EPOCH)


@pytest.mark.parametrize("page_size", [0, ORDER_HISTORY_PAGE_SIZE + 1])
def test_a_page_size_the_venue_does_not_serve_is_refused_before_any_request(
    page_size: int,
) -> None:
    transport = FakeTransport()

    with pytest.raises(ExecutionError, match="an order history page holds 1 to 500"):
        adapter(transport).orders_submitted_after(EPOCH, page_size=page_size)

    assert transport.calls == []


# --------------------------------------------------------------------------- #
# the comparison's requests over 600 journaled orders
# --------------------------------------------------------------------------- #


def test_600_journaled_orders_are_compared_in_at_most_three_requests(tmp_path: Path) -> None:
    store = journal_of(tmp_path, 600)
    rows = [venue_row(index) for index in range(1, 601)]
    transport = FakeTransport()
    transport.script(RequestMethod.GET, ORDERS_PATH, answered(rows[:500]), answered(rows[500:]))

    result = compare(tmp_path, store, transport)

    assert len(transport.calls) <= 3
    assert singles(transport) == []
    assert result.verdict == "RECONCILED", result.blocking_reasons
    assert result.orders_compared == 600


def test_only_the_orders_the_history_leaves_out_are_asked_about_by_themselves(
    tmp_path: Path,
) -> None:
    # The listing leaves out orders 7 and 555. Asked directly, the venue has
    # order 7 and does not have order 555, which it acknowledged.
    store = journal_of(tmp_path, 600)
    rows = [venue_row(index) for index in range(1, 601) if index not in {7, 555}]
    transport = FakeTransport()
    transport.script(RequestMethod.GET, ORDERS_PATH, answered(rows[:500]), answered(rows[500:]))
    transport.script(
        RequestMethod.GET,
        BY_CLIENT_ID,
        answered(venue_row(7)),
        answered({"message": "order not found"}, status=404),
    )

    result = compare(tmp_path, store, transport)

    assert len(transport.calls) <= 3 + 2
    assert [call["params"]["client_order_id"] for call in singles(transport)] == [
        venue_row(7)["client_order_id"],
        venue_row(555)["client_order_id"],
    ]
    assert [(row.code, row.subject) for row in result.breaks] == [
        (Code.REMOTE_ORDER_NOT_FOUND, order_id_at(555))
    ]
    assert result.verdict == "BREAKS_BLOCKING"


def test_an_order_repeated_unchanged_across_a_page_boundary_is_one_answer(
    tmp_path: Path,
) -> None:
    store = journal_of(tmp_path, 600)
    rows = [venue_row(index) for index in range(1, 601)]
    transport = FakeTransport()
    transport.script(
        RequestMethod.GET,
        ORDERS_PATH,
        answered(rows[:500]),
        answered([rows[499], *rows[500:]]),
    )

    result = compare(tmp_path, store, transport)

    assert result.verdict == "RECONCILED", result.blocking_reasons
    assert result.orders_compared == 600
    assert singles(transport) == []


def test_an_order_repeated_with_different_content_is_asked_about_by_itself(
    tmp_path: Path,
) -> None:
    # Order 500 reads as working on the first page and as filled on the second.
    # Neither row is chosen; the venue is asked, and says it is working.
    store = journal_of(tmp_path, 600)
    rows = [venue_row(index) for index in range(1, 601)]
    transport = FakeTransport()
    transport.script(
        RequestMethod.GET,
        ORDERS_PATH,
        answered(rows[:500]),
        answered([venue_row(500, status="filled", filled="1"), *rows[500:]]),
    )
    transport.script(RequestMethod.GET, BY_CLIENT_ID, answered(venue_row(500)))

    result = compare(tmp_path, store, transport)

    assert result.verdict == "RECONCILED", [row.as_json() for row in result.breaks]
    assert [call["params"]["client_order_id"] for call in singles(transport)] == [
        venue_row(500)["client_order_id"]
    ]


def test_a_history_page_that_cannot_be_read_blocks_and_asks_about_no_order(
    tmp_path: Path,
) -> None:
    store = journal_of(tmp_path, 600)
    rows = [venue_row(index) for index in range(1, 601)]
    transport = FakeTransport()
    transport.script(
        RequestMethod.GET,
        ORDERS_PATH,
        answered(rows[:500]),
        *(answered({"message": "too many requests"}, status=429),) * 3,
    )

    result = compare(tmp_path, store, transport)

    assert result.verdict == "BREAKS_BLOCKING"
    assert result.may_execute is False
    assert [reason.split(" [")[0] for reason in result.blocking_reasons] == [
        "the venue's order history since the bootstrap epoch could not be read"
    ]
    assert singles(transport) == []
