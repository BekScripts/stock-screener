"""P1-T13 — the paper transport keeps the account under its rate limit.

Alpaca allows an account 200 requests a minute and answers 429 above it. A 429
on a read failed the read, after three immediate retries straight back into the
limit; a 429 on an order submission left the order unresolved. Nothing paced
the runtime's requests.

Every test here runs the real certified transport over an `httpx.MockTransport`
venue, with a `RequestPacer` on a fake clock that advances only when the pacer
sleeps, so nothing really waits. The P1-T8 cycle at 200 orders is in
`test_p1_t8_end_to_end_cycle.py`. No test here reaches a network or a broker.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from pydantic import SecretStr

from stock_screener.execution import Code, ExecutionError, Order, OrderSide
from stock_screener.execution.external import (
    DEFAULT_REQUESTS_PER_MINUTE,
    MAX_VENUE_WAIT_SECONDS,
    AlpacaPaperAdapter,
    AlpacaPaperHttpTransport,
    BrokerCapabilities,
    BrokerEnvironment,
    ExternalBrokerAccountBinding,
    RequestAuditStore,
    RequestPacer,
    SubmissionIntentLog,
    SubmissionOutcome,
    SymbolMapping,
    client_order_id_for,
    prove_paper_environment,
)
from stock_screener.portfolio_risk import SecurityIdentity

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

pytestmark = pytest.mark.integration

PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
AAPL = SecurityIdentity(kind="COMPANY", identity_id=11, symbol="AAPL")


# --------------------------------------------------------------------------- #
# harness
# --------------------------------------------------------------------------- #


@dataclass
class FakeTime:
    """A clock that moves only when something sleeps on it.

    Attributes:
        now: Monotonic seconds.
        epoch: What Unix time reads when `now` is zero.
        sleeps: Every sleep, in order.
    """

    now: float = 0.0
    epoch: float = 1_793_000_000.0
    sleeps: list[float] = field(default_factory=list)

    def monotonic(self) -> float:
        """The monotonic clock."""
        return self.now

    def time(self) -> float:
        """The wall clock, in Unix seconds."""
        return self.epoch + self.now

    def sleep(self, seconds: float) -> None:
        """Wait, by moving both clocks on."""
        self.sleeps.append(seconds)
        self.now += seconds

    def pacer(self, per_minute: int = DEFAULT_REQUESTS_PER_MINUTE) -> RequestPacer:
        """A pacer on this clock."""
        return RequestPacer(
            requests_per_minute=per_minute,
            clock=self.monotonic,
            wall_clock=self.time,
            sleep=self.sleep,
        )


@dataclass
class Venue:
    """A scripted paper venue that notes when each request reached it.

    Attributes:
        clock: The clock the requests are timed on.
        answer: Builds each reply from the request and how many came before it.
        arrivals: Each request's arrival time, method, path and query.
    """

    clock: FakeTime
    answer: Callable[[httpx.Request, int], httpx.Response]
    arrivals: list[tuple[float, str, str, dict[str, str]]] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        """Record one request and answer it."""
        count = len(self.arrivals)
        self.arrivals.append(
            (self.clock.now, request.method, request.url.path, dict(request.url.params))
        )
        return self.answer(request, count)

    def times(self) -> list[float]:
        """When each request arrived."""
        return [arrival[0] for arrival in self.arrivals]


def account_body() -> dict[str, Any]:
    """The bound account, as the venue reports it."""
    return {"id": ACCOUNT_ID, "status": "ACTIVE", "cash": "100000.00", "is_paper": True}


def adapter(
    venue: Venue, pacer: RequestPacer, *, audit: RequestAuditStore | None = None
) -> AlpacaPaperAdapter:
    """The certified adapter over the real transport, with the venue under it."""
    transport = AlpacaPaperHttpTransport(
        origin=PAPER,
        key_id=SecretStr("PKTESTKEY01"),
        secret_key=SecretStr("not-a-real-secret"),
        audit=audit,
        client=httpx.Client(base_url=PAPER, transport=httpx.MockTransport(venue.handle)),
        pacer=pacer,
    )
    binding = ExternalBrokerAccountBinding.paper(
        provider="ALPACA",
        account_id=ACCOUNT_ID,
        proof=prove_paper_environment(
            environment=BrokerEnvironment.PAPER, base_url=PAPER, key_id="PKTESTKEY01"
        ),
        capabilities=BrokerCapabilities(),
    )
    return AlpacaPaperAdapter(
        transport=transport,
        binding=binding,
        mapping=SymbolMapping.from_symbols({("COMPANY", 11): "AAPL"}),
    )


def rate_limit_headers(clock: FakeTime, *, remaining: int, reset_in: float) -> dict[str, str]:
    """The venue's own count, as Alpaca sends it on every response."""
    return {
        "X-Ratelimit-Limit": "200",
        "X-Ratelimit-Remaining": str(remaining),
        "X-Ratelimit-Reset": str(int(clock.time() + reset_in)),
    }


def busiest_minute(times: list[float]) -> int:
    """The most requests in any rolling 60 seconds, starting at any request."""
    ordered = sorted(times)
    return max(
        (bisect.bisect_left(ordered, start + 60.0) - index for index, start in enumerate(ordered)),
        default=0,
    )


# --------------------------------------------------------------------------- #
# AC1 — the budget holds over any rolling minute, and nothing is lost
# --------------------------------------------------------------------------- #


def test_400_reads_never_exceed_the_budget_in_any_rolling_minute() -> None:
    clock = FakeTime()
    venue = Venue(clock, lambda _request, _count: httpx.Response(404, json={}))
    paced = adapter(venue, clock.pacer(180))
    order_ids = [f"ORD-{index:03d}" for index in range(400)]

    for order_id in order_ids:
        paced.read_order(order_id)

    assert busiest_minute(venue.times()) <= 180
    assert [arrival[3]["client_order_id"] for arrival in venue.arrivals] == [
        client_order_id_for(order_id) for order_id in order_ids
    ]
    assert clock.now >= 120.0, "400 requests at 180 a minute take over two minutes"


def test_a_burst_under_the_budget_is_not_slowed() -> None:
    clock = FakeTime()
    venue = Venue(clock, lambda _request, _count: httpx.Response(404, json={}))
    paced = adapter(venue, clock.pacer(180))

    for index in range(180):
        paced.read_order(f"ORD-{index:03d}")

    assert clock.sleeps == []


# --------------------------------------------------------------------------- #
# AC2 — the venue's own count
# --------------------------------------------------------------------------- #


def _answering_with(headers: dict[str, str]) -> Callable[[httpx.Request, int], httpx.Response]:
    """The account, with `headers` on the first response only."""

    def answer(_request: httpx.Request, count: int) -> httpx.Response:
        return httpx.Response(200, json=account_body(), headers=headers if count == 0 else {})

    return answer


@pytest.mark.parametrize("remaining", [0, 5])
def test_a_venue_at_its_floor_holds_the_next_request_until_its_reset(remaining: int) -> None:
    clock = FakeTime()
    venue = Venue(
        clock, _answering_with(rate_limit_headers(clock, remaining=remaining, reset_in=30))
    )
    paced = adapter(venue, clock.pacer())

    paced.account_evidence()
    paced.account_evidence()

    assert clock.sleeps == [30.0]
    assert venue.times() == [0.0, 30.0]


def test_a_venue_with_room_left_holds_nothing() -> None:
    clock = FakeTime()
    venue = Venue(clock, _answering_with(rate_limit_headers(clock, remaining=6, reset_in=30)))
    paced = adapter(venue, clock.pacer())

    paced.account_evidence()
    paced.account_evidence()

    assert clock.sleeps == []


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Ratelimit-Remaining": "0"},
        {"X-Ratelimit-Remaining": "none", "X-Ratelimit-Reset": "soon"},
    ],
)
def test_a_response_without_a_readable_count_is_paced_by_the_budget_alone(
    headers: dict[str, str],
) -> None:
    clock = FakeTime()
    venue = Venue(clock, _answering_with(headers))
    paced = adapter(venue, clock.pacer())

    paced.account_evidence()
    paced.account_evidence()

    assert clock.sleeps == []


def test_a_reset_further_off_than_the_window_waits_only_the_window() -> None:
    clock = FakeTime()
    venue = Venue(clock, _answering_with(rate_limit_headers(clock, remaining=0, reset_in=3_600)))
    paced = adapter(venue, clock.pacer())

    paced.account_evidence()
    paced.account_evidence()

    assert clock.sleeps == [MAX_VENUE_WAIT_SECONDS]


# --------------------------------------------------------------------------- #
# AC3 — a read backs off, and says how long it waited
# --------------------------------------------------------------------------- #


def test_a_read_refused_for_volume_waits_for_the_reset_and_records_the_wait() -> None:
    clock = FakeTime()

    def answer(_request: httpx.Request, count: int) -> httpx.Response:
        if count == 0:
            return httpx.Response(
                429,
                json={"message": "too many requests"},
                headers=rate_limit_headers(clock, remaining=0, reset_in=20),
            )
        return httpx.Response(200, json=account_body())

    venue = Venue(clock, answer)

    evidence = adapter(venue, clock.pacer()).account_evidence()

    assert evidence.value.account_id == ACCOUNT_ID
    assert evidence.waited_seconds == 20.0
    assert clock.sleeps == [20.0]
    assert venue.times() == [0.0, 20.0]


def test_a_read_refused_with_no_reset_backs_off_and_records_the_wait() -> None:
    clock = FakeTime()

    def answer(_request: httpx.Request, count: int) -> httpx.Response:
        if count == 0:
            return httpx.Response(429, json={"message": "too many requests"})
        return httpx.Response(200, json=account_body())

    venue = Venue(clock, answer)

    evidence = adapter(venue, clock.pacer()).account_evidence()

    assert evidence.waited_seconds == 1.0
    assert venue.times() == [0.0, 1.0]


def test_a_read_refused_every_time_backs_off_longer_and_still_fails() -> None:
    clock = FakeTime()
    venue = Venue(
        clock, lambda _request, _count: httpx.Response(429, json={"message": "too many requests"})
    )

    with pytest.raises(ExecutionError, match="the account could not be read") as refused:
        adapter(venue, clock.pacer()).account_evidence()

    assert refused.value.code == Code.BROKER_UNREACHABLE
    assert clock.sleeps == [1.0, 2.0]
    assert len(venue.arrivals) == 3


def test_a_read_that_needed_no_wait_records_none() -> None:
    clock = FakeTime()
    venue = Venue(clock, lambda _request, _count: httpx.Response(200, json=account_body()))

    evidence = adapter(venue, clock.pacer()).account_evidence()

    assert evidence.waited_seconds == 0.0


# --------------------------------------------------------------------------- #
# AC4 — a submission is paced before it is sent, and never resent
# --------------------------------------------------------------------------- #


def test_a_paced_submission_refused_for_volume_is_sent_once_and_resolved_by_asking(
    tmp_path: Path,
) -> None:
    # The POST is answered 429 with no reset; the lookups that follow find the
    # order was never placed. Exactly one POST reaches the venue either way.
    clock = FakeTime()

    def answer(request: httpx.Request, _count: int) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(429, json={"message": "too many requests"})
        return httpx.Response(404, json={"message": "order not found"})

    venue = Venue(clock, answer)
    paced = adapter(venue, clock.pacer(), audit=RequestAuditStore(tmp_path / "audit"))
    order = Order(
        order_id="ORD-1",
        execution_plan_id="PLAN-1",
        authorization_fingerprint="f" * 64,
        identity=AAPL,
        side=OrderSide.BUY,
        quantity=Decimal(10),
        sizing_price=Decimal("100.00"),
        created_at="2026-11-02T14:35:00+00:00",
    )

    result = paced.submit(
        order,
        log=SubmissionIntentLog(tmp_path / "submissions"),
        recorded_at="2026-11-02T14:35:01+00:00",
    )

    posts = [arrival for arrival in venue.arrivals if arrival[1] == "POST"]
    assert len(posts) == 1
    assert result.mutating_requests == 1
    assert result.outcome is SubmissionOutcome.NOT_SUBMITTED


def test_a_submission_waits_its_turn_under_the_budget(tmp_path: Path) -> None:
    clock = FakeTime()
    venue = Venue(clock, lambda _request, _count: httpx.Response(404, json={}))
    paced = adapter(venue, clock.pacer(2), audit=RequestAuditStore(tmp_path / "audit"))
    paced.read_order("ORD-A")
    paced.read_order("ORD-B")
    venue.answer = lambda request, _count: (
        httpx.Response(200, json=_accepted(request))
        if request.method == "POST"
        else httpx.Response(404, json={})
    )
    order = Order(
        order_id="ORD-1",
        execution_plan_id="PLAN-1",
        authorization_fingerprint="f" * 64,
        identity=AAPL,
        side=OrderSide.BUY,
        quantity=Decimal(10),
        sizing_price=Decimal("100.00"),
        created_at="2026-11-02T14:35:00+00:00",
    )

    result = paced.submit(
        order,
        log=SubmissionIntentLog(tmp_path / "submissions"),
        recorded_at="2026-11-02T14:35:01+00:00",
    )

    assert result.outcome is SubmissionOutcome.REMOTE_CONFIRMED
    assert venue.arrivals[-1][1] == "POST"
    assert venue.arrivals[-1][0] == 60.0, "the POST waited for the first read to leave the window"


def _accepted(request: httpx.Request) -> dict[str, Any]:
    """The venue accepting the order a POST carried."""
    import json

    body = json.loads(request.content)
    return {
        "id": "remote-1",
        "client_order_id": body["client_order_id"],
        "symbol": body["symbol"],
        "side": body["side"],
        "qty": str(body["qty"]),
        "filled_qty": "0",
        "status": "accepted",
        "type": "market",
        "time_in_force": "day",
    }


# --------------------------------------------------------------------------- #
# the pacer itself
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("per_minute", [0, -1])
def test_a_budget_that_could_never_send_is_refused(per_minute: int) -> None:
    with pytest.raises(ExecutionError, match="at least one request a minute") as refused:
        RequestPacer(requests_per_minute=per_minute)

    assert refused.value.code == Code.BROKER_CAPABILITY_UNSUPPORTED


def test_the_transport_is_paced_at_the_configured_budget_by_default() -> None:
    from stock_screener.config import Settings

    settings = Settings(
        alpaca_paper_key_id=SecretStr("PKTESTKEY01"),
        alpaca_paper_secret_key=SecretStr("not-a-real-secret"),
        alpaca_paper_requests_per_minute=120,
    )

    transport = AlpacaPaperHttpTransport.from_settings(settings)

    assert transport.pacer is not None
    assert transport.pacer.requests_per_minute == 120
    transport.close()


@pytest.mark.parametrize("per_minute", [0, 201])
def test_a_configured_budget_outside_the_accounts_limit_is_refused(per_minute: int) -> None:
    from pydantic import ValidationError

    from stock_screener.config import Settings

    with pytest.raises(ValidationError, match="alpaca_paper_requests_per_minute"):
        Settings(alpaca_paper_requests_per_minute=per_minute)
