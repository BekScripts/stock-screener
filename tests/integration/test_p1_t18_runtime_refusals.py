"""P1-T18 (F-4, F-2) — a runtime refusal is a recorded run, and a stuck order an incident.

The coordinator recorded a refusal as a `BLOCKED` run only for the exception
types the composition handed it, and that was `StrategyError` alone. A
`RuntimeBindingError` from the planner or the submission authority —
`FILLS_AWAITING_SETTLEMENT`, `BATCH_EXCEEDS_EXECUTION_WINDOW` — escaped: `run-due`
printed one line and exited 1, but the run journal never said why, and the run
was left in `PLANNING`.

Some of those refusals can arrive after orders reached the venue: the
settlement of the batch just sent refuses its fills after the orders are out.
Recording that as `BLOCKED` would say a gate stopped the run before anything
happened.

F-2: an order the venue reports terminal in a state the order lifecycle cannot
move it to stays outstanding, and every later plan is refused with
`FILLS_AWAITING_SETTLEMENT` — failing closed, with nothing pointing at the
order. Settlement now opens one blocking incident naming it.

These tests drive everything through the production composition, the real
coordinator and the real `paper-ops` commands, against a temporary root, an
in-memory score store and a scripted paper venue. Nothing reaches a network, a
real runtime root, a research database or a broker.
"""

from __future__ import annotations

import json
import socket
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_DOWN, Decimal
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from pydantic import SecretStr

from stock_screener.paper_operations import OperationsMode
from stock_screener.paper_runtime import write_risk_policy, write_symbol_mapping
from stock_screener.paper_runtime.binding import RUNTIME_DIRECTORY
from stock_screener.paper_runtime.composition import compose_operations
from stock_screener.strategies import load_bundle

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

PAPER = "https://paper-api.alpaca.markets"
PAPER_HOST = "paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
SYMBOLS: dict[int, str] = {1: "AAA", 2: "BBB", 3: "CCC"}
OPENING_CASH = Decimal("100000.00")
#: 16:00 New York on the last session of October: the month-end decision.
OCTOBER_DECISION = "2026-10-30T20:00:30+00:00"
#: 09:35 New York on the next session: its execution.
OCTOBER_EXECUTION = "2026-11-02T14:35:00+00:00"
#: 09:59 New York on the execution session: one minute before its window closes.
LAST_MINUTE = "2026-11-02T14:59:00+00:00"
#: 16:00 New York on 2026-11-30 and 09:35 on 2026-12-01, in the two-month root.
NOVEMBER_DECISION = "2026-11-30T21:00:30+00:00"
NOVEMBER_EXECUTION = "2026-12-01T14:35:00+00:00"
#: 12:00 New York on the session after the execution: an observation.
NOVEMBER_3_OBSERVATION = "2026-11-03T17:00:30+00:00"
#: 12:00 New York on 2026-11-27, an observation in the two-month root.
NOVEMBER_27_OBSERVATION = "2026-11-27T17:00:30+00:00"
#: The minute the scripted executions trade in, from its first second.
FILLS_FROM = datetime(2026, 11, 2, 14, 35, tzinfo=UTC)
FILL_PRICE = Decimal("99.80")


# --------------------------------------------------------------------------- #
# harness
# --------------------------------------------------------------------------- #


@dataclass
class FakeSettings:
    """Typed settings, as the CLI reads them. No environment is touched."""

    database_url: str = "sqlite:///:memory:"
    alpaca_paper_base_url: str = PAPER
    alpaca_paper_account_id: str = ACCOUNT_ID
    alpaca_paper_key_id: Any = None
    alpaca_paper_secret_key: Any = None

    def __post_init__(self) -> None:
        """Attach masked test credentials."""
        self.alpaca_paper_key_id = SecretStr("PKTESTKEY01")
        self.alpaca_paper_secret_key = SecretStr("not-a-real-secret")


@dataclass
class Venue:
    """A scripted Alpaca PAPER account that accepts orders and reports fills.

    Each symbol either fills in full the moment it is accepted, or keeps
    working until the test changes it. It keeps its own orders, executions,
    positions and cash, so a reconciliation compares the book with what this
    venue says happened. It answers only the paper host.
    """

    #: Symbols whose orders are accepted and never trade.
    working: set[str] = field(default_factory=set)
    #: Symbols whose orders fill half and keep working.
    partial: set[str] = field(default_factory=set)
    #: Called with each accepted order, before the venue answers the POST.
    on_order: Callable[[dict[str, Any]], None] | None = None
    #: The pacer the runtime's transport is composed with; `None` is the default.
    pacer: Any = None
    orders: list[dict[str, Any]] = field(default_factory=list)
    fills: list[dict[str, Any]] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def client(self) -> httpx.Client:
        """An HTTP client whose network is this script."""
        return httpx.Client(
            base_url=PAPER, transport=httpx.MockTransport(self._handle), timeout=5.0
        )

    @property
    def posts(self) -> list[dict[str, Any]]:
        """Every order submission that reached the venue."""
        return [row for row in self.calls if row["method"] == "POST"]

    def order_for(self, symbol: str) -> dict[str, Any]:
        """The venue's order for a symbol."""
        return next(row for row in self.orders if row["symbol"] == symbol)

    def held(self) -> dict[str, Decimal]:
        """The quantity the venue holds per symbol: every execution that traded."""
        totals: dict[str, Decimal] = {}
        for row in self.fills:
            totals[row["symbol"]] = totals.get(row["symbol"], Decimal(0)) + Decimal(row["qty"])
        return totals

    def cash(self) -> Decimal:
        """Opening cash less what the executions cost, in cents."""
        spent = sum((Decimal(row["qty"]) * Decimal(row["price"]) for row in self.fills), Decimal(0))
        return (OPENING_CASH - spent).quantize(Decimal("0.01"))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        """Answer one request, or refuse a host that is not the paper venue."""
        if request.url.host != PAPER_HOST:
            raise AssertionError(f"a request reached a host other than the venue: {request.url}")
        path = request.url.path
        body = json.loads(request.content) if request.content else {}
        self.calls.append({"method": request.method, "path": path, "json": body})
        if request.method == "POST" and path == "/v2/orders":
            return httpx.Response(200, json=self._accept(body))
        if path == "/v2/account":
            cash = str(self.cash())
            return httpx.Response(
                200,
                json={
                    "id": ACCOUNT_ID,
                    "account_number": "PA123",
                    "status": "ACTIVE",
                    "cash": cash,
                    "equity": cash,
                    "buying_power": cash,
                    "portfolio_value": cash,
                    "trading_blocked": False,
                    "account_blocked": False,
                    "pattern_day_trader": False,
                },
            )
        if path == "/v2/positions":
            return httpx.Response(
                200,
                json=[
                    {"symbol": symbol, "qty": str(quantity), "side": "long"}
                    for symbol, quantity in sorted(self.held().items())
                ],
            )
        if path.startswith("/v2/account/activities"):
            wanted = request.url.params.get("order_id")
            return httpx.Response(
                200, json=[row for row in self.fills if not wanted or row["order_id"] == wanted]
            )
        if path == "/v2/orders:by_client_order_id":
            wanted = request.url.params.get("client_order_id")
            for row in self.orders:
                if row["client_order_id"] == wanted:
                    return httpx.Response(200, json=row)
            return httpx.Response(404, json={"message": "order not found"})
        if path == "/v2/orders":
            params = request.url.params
            if params.get("status", "all") == "open":
                working = {"accepted", "new", "partially_filled"}
                return httpx.Response(
                    200, json=[row for row in self.orders if row["status"] in working]
                )
            cursor = params.get("after_order_id")
            start = 0 if cursor is None else [row["id"] for row in self.orders].index(cursor) + 1
            return httpx.Response(
                200, json=self.orders[start : start + int(params.get("limit", "50"))]
            )
        return httpx.Response(200, json={})

    def _accept(self, body: dict[str, Any]) -> dict[str, Any]:
        """Accept one order and, unless it is scripted to work, fill it in full."""
        remote_id = f"remote-{len(self.orders) + 1}"
        symbol = str(body["symbol"])
        order = {
            "id": remote_id,
            "client_order_id": str(body["client_order_id"]),
            "symbol": symbol,
            "side": str(body["side"]),
            "qty": str(body["qty"]),
            "filled_qty": "0",
            "status": "accepted",
            "type": "market",
            "time_in_force": "day",
        }
        if symbol not in self.working:
            quantity = Decimal(order["qty"])
            traded = (
                (quantity / 2).quantize(Decimal("0.000001"), ROUND_DOWN)
                if symbol in self.partial
                else quantity
            )
            order["filled_qty"] = str(traded)
            order["status"] = "partially_filled" if symbol in self.partial else "filled"
            self.fills.append(
                {
                    "id": f"exec-{remote_id}-1",
                    "activity_type": "FILL",
                    "type": "partial_fill" if symbol in self.partial else "fill",
                    "order_id": remote_id,
                    "symbol": symbol,
                    "side": order["side"],
                    "qty": str(traded),
                    "price": str(FILL_PRICE),
                    "transaction_time": (
                        FILLS_FROM + timedelta(seconds=10 + len(self.fills))
                    ).strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
            )
        self.orders.append(order)
        if self.on_order is not None:
            self.on_order(order)
        # The venue answers the POST before anything trades.
        return {**order, "filled_qty": "0", "status": "accepted"}


def author_operator_inputs(root: Any) -> None:
    """Author the risk policy and symbol mapping a runtime needs to compose.

    Test limits, deliberately wide so risk does not constrain what these tests
    are about. Nothing authorises them for anything.
    """
    write_risk_policy(
        root,
        {
            "policy_id": "ALPHATRADER_PAPER",
            "policy_version": "V1",
            "max_gross_exposure": 1.0,
            "max_net_exposure": 1.0,
            "max_position_weight": 1.0,
            "max_positions": 50,
            "min_cash_weight": 0.0,
            "construction_mode": "PRESERVE_ABSOLUTE_WEIGHTS",
            "max_trade_notional_weight": None,
            "min_position_weight": None,
            "max_portfolio_volatility": None,
            "max_position_adv_fraction": None,
            "max_trade_adv_fraction": None,
            "drawdown_bands": [[-0.20, 0.0, "drawdown>=20%"]],
            "max_risk_metric_age_seconds": 345600.0,
            "correlation_threshold": None,
            "max_correlated_pair_exposure": None,
            "production_authorized": False,
        },
    )
    write_symbol_mapping(
        root,
        [
            {"kind": "COMPANY", "identity_id": key, "symbol": value, "fractionable": True}
            for key, value in SYMBOLS.items()
        ],
    )


def store_cross_section(db: Session, *, score_date: date, count: int = 21) -> None:
    """Write one session's score snapshots, as the scoring pass would."""
    from data_access import Company, ScoreSnapshot

    for index in range(1, count + 1):
        if db.get(Company, index) is None:
            db.add(Company(id=index, ticker=f"T{index}", name=f"Co {index}"))
        db.add(
            ScoreSnapshot(
                company_id=index,
                score_date=score_date,
                score_version="COMPOUNDER_V1_2",
                scoring_status="SCORED",
                final_score=90.0 - index,
                freshness="CURRENT",
                calculated_at=datetime(
                    score_date.year, score_date.month, score_date.day, 7, 40, tzinfo=UTC
                ),
                coverage="MARKET",
            )
        )
    db.flush()


def compose_slot(runtime: Any, *, venue: Venue, db: Session, now: str) -> Any:
    """Compose the slot open at `now` through the production root."""
    runtime.clock.set(now)
    slot = runtime.schedule.slot_for(now)
    assert slot is not None, f"no slot is open at {now}"
    return compose_operations(
        settings=FakeSettings(),
        root=runtime.root,
        binding=runtime.binding,
        slot=slot,
        schedule=runtime.schedule,
        calendar=runtime.calendar,
        mode=OperationsMode.EXTERNAL_PAPER,
        clock=runtime.clock,
        code_commit="3e254a2",
        bundle_for=lambda session: load_bundle(db, score_date=date.fromisoformat(session)),
        client=venue.client(),
        marks={f"COMPANY:{key}": Decimal("100.00") for key in SYMBOLS},
        pacer=venue.pacer,
    )


def run_slot(runtime: Any, *, venue: Venue, db: Session, now: str) -> Any:
    """Compose and run the slot open at `now`, exactly as `run-due` does.

    Returns:
        The run outcome, or the exception the coordinator raised.
    """
    composition = compose_slot(runtime, venue=venue, db=db, now=now)
    try:
        return composition.coordinator.run_due(
            mode=OperationsMode.EXTERNAL_PAPER, plan_and_submit=composition.planner
        )
    except Exception as exc:
        return exc
    finally:
        composition.close()


@dataclass
class CliRun:
    """What one `paper-ops run-due` invocation printed."""

    exit_code: int
    output: str
    exception: BaseException | None

    @property
    def alert_lines(self) -> list[str]:
        """The one-line refusals and failures the tick alerts on."""
        return [
            line
            for line in self.output.splitlines()
            if line.startswith(("BLOCKED:", "STOPPED:", "FAILED:"))
        ]


def run_due_command(
    runtime: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
    *,
    venue: Venue,
    db: Session,
    now: str,
) -> CliRun:
    """Invoke the real `paper-ops run-due --mode EXTERNAL_PAPER` at an instant.

    Replaced: the settings, the calendar and schedule (the fixture's), the score
    reader, the clock, and the composition's HTTP client. The command, the
    composition root, the coordinator and the planner are the production ones.
    """
    from typer.testing import CliRunner

    import stock_screener.cli as cli
    import stock_screener.paper_operations as operations
    from stock_screener.cli import app
    from stock_screener.paper_runtime import composition

    runtime.clock.set(now)
    real_compose = composition.compose_operations

    def compose_offline(**kwargs: Any) -> Any:
        return real_compose(
            **kwargs,
            client=venue.client(),
            marks={f"COMPANY:{key}": Decimal("100.00") for key in SYMBOLS},
            pacer=venue.pacer,
        )

    def reader(session: str) -> Any:
        return load_bundle(db, score_date=date.fromisoformat(session))

    monkeypatch.setattr(cli, "_bootstrap", FakeSettings)
    monkeypatch.setattr(cli, "_runtime_calendar", lambda *_a, **_k: runtime.calendar)
    monkeypatch.setattr(cli, "_runtime_schedule", lambda _calendar: runtime.schedule)
    monkeypatch.setattr(cli, "_runtime_bundle_reader", lambda _settings: reader)
    monkeypatch.setattr(cli, "_git_commit", lambda: "3e254a2")
    monkeypatch.setattr(operations, "SystemClock", lambda: runtime.clock)
    monkeypatch.setattr(composition, "compose_operations", compose_offline)
    monkeypatch.chdir(tmp_path)  # the fixture's root is tmp_path / ".operations"

    result = CliRunner().invoke(app, ["paper-ops", "run-due", "--mode", "EXTERNAL_PAPER"])
    return CliRun(exit_code=result.exit_code, output=result.output, exception=result.exception)


def journal_of(runtime: Any) -> list[Any]:
    """Every entry in the operations run journal, in order."""
    from stock_screener.paper_operations.run_journal import OperationsRunJournal

    return list(OperationsRunJournal(runtime.root).entries())


def run_states(runtime: Any, run_id: str) -> list[str]:
    """The states one run passed through, in order."""
    return [
        str(entry.to_state)
        for entry in journal_of(runtime)
        if entry.run_id == run_id and entry.to_state is not None
    ]


def last_run_id(runtime: Any) -> str:
    """The run that recorded the latest state change."""
    return next(
        str(entry.run_id) for entry in reversed(journal_of(runtime)) if entry.to_state is not None
    )


def completions(runtime: Any, run_id: str) -> list[str]:
    """The `RUN_COMPLETED` details one run recorded."""
    return [
        entry.detail
        for entry in journal_of(runtime)
        if entry.run_id == run_id and str(entry.event_type) == "RUN_COMPLETED"
    ]


def decision_status(runtime: Any, session: str) -> str:
    """A decision's lifecycle status."""
    from stock_screener.paper_runtime import StrategyDecisionStore

    return str(StrategyDecisionStore(runtime.root).require(session).status)


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Refuse every socket connection for the duration of a test."""

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("a test opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    yield


@dataclass
class PacingClock:
    """A clock that moves only when the pacer sleeps on it."""

    now: float = 0.0
    epoch: float = 1_793_000_000.0

    def monotonic(self) -> float:
        """Monotonic seconds."""
        return self.now

    def time(self) -> float:
        """Unix seconds."""
        return self.epoch + self.now

    def sleep(self, seconds: float) -> None:
        """Wait, by moving the clock on."""
        self.now += seconds


def one_a_minute() -> Any:
    """A pacer allowing one request a minute: room for one order in the last minute."""
    from stock_screener.execution.external import RequestPacer

    clock = PacingClock()
    return RequestPacer(
        requests_per_minute=1, clock=clock.monotonic, wall_clock=clock.time, sleep=clock.sleep
    )


def decided(runtime: Any, db: Session, venue: Venue) -> None:
    """Author the inputs and take October's decision."""
    author_operator_inputs(runtime.root)
    store_cross_section(db, score_date=date(2026, 10, 30))
    outcome = run_slot(runtime, venue=venue, db=db, now=OCTOBER_DECISION)
    assert str(outcome.report.status) == "COMPLETED_NO_ACTION", outcome


def awaiting_settlement(runtime: Any, db: Session) -> Venue:
    """October's batch left BBB working at the venue, and November is decided.

    Its execution on 2026-12-01 has a decision to execute and an earlier batch
    that has not settled into the book.
    """
    venue = Venue(working={"BBB"})
    decided(runtime, db, venue)
    run_slot(runtime, venue=venue, db=db, now=OCTOBER_EXECUTION)
    assert decision_status(runtime, "2026-10-30") == "EXECUTION_SUBMITTED"
    store_cross_section(db, score_date=date(2026, 11, 30))
    outcome = run_slot(runtime, venue=venue, db=db, now=NOVEMBER_DECISION)
    assert str(outcome.report.status) == "COMPLETED_NO_ACTION", outcome.report.blockers
    assert decision_status(runtime, "2026-11-30") == "DECIDED"
    return venue


def deposit_after_the_fills(runtime: Any) -> None:
    """Book a cash deposit dated after every execution the batch will have.

    The batch's fills then take effect before the book's last event, so
    accounting refuses them: the settlement of the batch just sent refuses
    after its orders are at the venue.
    """
    from stock_screener.portfolio_accounting import (
        CashFlowDirection,
        EventType,
        ExternalCashFlowEvent,
        PortfolioStore,
    )

    store = PortfolioStore(
        runtime.root / RUNTIME_DIRECTORY / "portfolio",
        accounting_version=runtime.binding.accounting_engine_version,
        generation=runtime.binding.accounting_generation,
    )
    store.commit(
        store.load_ledger(),
        ExternalCashFlowEvent(
            event_id="DEPOSIT-2026-11-02",
            event_type=EventType.EXTERNAL_CASH_FLOW,
            effective_at="2026-11-02T18:00:00+00:00",
            source_id="TEST_OPERATOR",
            source_fingerprint="deposit-evidence",
            direction=CashFlowDirection.DEPOSIT,
            amount=Decimal("1000.00"),
        ),
    )


# --------------------------------------------------------------------------- #
# AC3 — a refusal before any order is a recorded BLOCKED run
# --------------------------------------------------------------------------- #


def test_a_batch_the_window_cannot_send_is_recorded_blocked_with_its_code(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    runtime = paper_cycle_runtime
    venue = Venue(pacer=one_a_minute())
    decided(runtime, session, venue)

    raised = run_slot(runtime, venue=venue, db=session, now=LAST_MINUTE)

    run_id = last_run_id(runtime)
    assert "BATCH_EXCEEDS_EXECUTION_WINDOW" in str(raised)
    assert run_states(runtime, run_id)[-2:] == ["PLANNING", "BLOCKED"]
    assert completions(runtime, run_id) == ["status BLOCKED"]
    assert venue.posts == []


def test_the_blocked_runs_journal_names_the_code(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    runtime = paper_cycle_runtime
    venue = Venue(pacer=one_a_minute())
    decided(runtime, session, venue)

    run_slot(runtime, venue=venue, db=session, now=LAST_MINUTE)

    blocked = [
        entry
        for entry in journal_of(runtime)
        if entry.to_state is not None and str(entry.to_state) == "BLOCKED"
    ]
    assert len(blocked) == 1
    assert blocked[0].detail.startswith("BATCH_EXCEEDS_EXECUTION_WINDOW:")


def test_run_due_reports_a_batch_the_window_cannot_send_once_and_exits_one(
    paper_cycle_runtime: Any,
    session: Session,
    no_network: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    runtime = paper_cycle_runtime
    venue = Venue(pacer=one_a_minute())
    decided(runtime, session, venue)

    run = run_due_command(runtime, monkeypatch, tmp_path, venue=venue, db=session, now=LAST_MINUTE)

    assert run.exit_code == 1
    assert isinstance(run.exception, SystemExit)
    assert len(run.alert_lines) == 1, run.output
    assert run.alert_lines[0].startswith("BLOCKED: BATCH_EXCEEDS_EXECUTION_WINDOW: ")
    assert completions(runtime, last_run_id(runtime)) == ["status BLOCKED"]
    assert venue.posts == []


def test_an_execution_over_an_unsettled_batch_is_recorded_blocked_with_its_code(
    paper_two_month_runtime: Any, session: Session, no_network: None
) -> None:
    runtime = paper_two_month_runtime
    venue = awaiting_settlement(runtime, session)
    posts_before = len(venue.posts)

    raised = run_slot(runtime, venue=venue, db=session, now=NOVEMBER_EXECUTION)

    run_id = last_run_id(runtime)
    assert "FILLS_AWAITING_SETTLEMENT" in str(raised)
    assert run_states(runtime, run_id)[-2:] == ["PLANNING", "BLOCKED"]
    assert completions(runtime, run_id) == ["status BLOCKED"]
    assert len(venue.posts) == posts_before


def test_run_due_reports_an_unsettled_batch_once_and_exits_one(
    paper_two_month_runtime: Any,
    session: Session,
    no_network: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    runtime = paper_two_month_runtime
    venue = awaiting_settlement(runtime, session)
    posts_before = len(venue.posts)

    run = run_due_command(
        runtime, monkeypatch, tmp_path, venue=venue, db=session, now=NOVEMBER_EXECUTION
    )

    assert run.exit_code == 1
    assert len(run.alert_lines) == 1, run.output
    assert run.alert_lines[0].startswith("BLOCKED: FILLS_AWAITING_SETTLEMENT: ")
    assert completions(runtime, last_run_id(runtime)) == ["status BLOCKED"]
    assert len(venue.posts) == posts_before


# --------------------------------------------------------------------------- #
# AC4 — a refusal after an order was sent is never a clean BLOCKED
# --------------------------------------------------------------------------- #


def test_a_settlement_refusal_after_the_orders_went_out_is_not_blocked(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    runtime = paper_cycle_runtime
    venue = Venue()
    decided(runtime, session, venue)
    deposit_after_the_fills(runtime)

    outcome = run_slot(runtime, venue=venue, db=session, now=OCTOBER_EXECUTION)

    run_id = outcome.report.run_id
    assert len(venue.posts) == 3
    assert str(outcome.report.status) == "FAILED"
    assert "BLOCKED" not in run_states(runtime, run_id)
    assert run_states(runtime, run_id)[-3:] == ["PLANNING", "EXECUTING", "FAILED"]


def test_the_failed_run_reports_the_orders_that_went_out_and_the_refusal(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    runtime = paper_cycle_runtime
    venue = Venue()
    decided(runtime, session, venue)
    deposit_after_the_fills(runtime)

    report = run_slot(runtime, venue=venue, db=session, now=OCTOBER_EXECUTION).report

    assert report.orders_submitted == 3
    assert report.external_mutations == 3
    assert report.blockers[0].startswith("FILL_ADMISSION_WOULD_REGRESS:")
    assert "3 order(s) reached the venue before this refusal" in report.blockers[1]


def test_the_orders_that_went_out_are_never_submitted_again(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    runtime = paper_cycle_runtime
    venue = Venue()
    decided(runtime, session, venue)
    deposit_after_the_fills(runtime)
    first = run_slot(runtime, venue=venue, db=session, now=OCTOBER_EXECUTION)

    again = run_slot(runtime, venue=venue, db=session, now=OCTOBER_EXECUTION)

    assert decision_status(runtime, "2026-10-30") == "EXECUTION_SUBMITTED"
    assert again.recovered is True
    assert str(again.report.status) == "FAILED"
    assert again.report.blockers[0].startswith("RUN_ALREADY_COMPLETED:")
    assert again.report.run_id == first.report.run_id
    assert len(venue.posts) == 3


def test_run_due_reports_a_refusal_after_orders_as_one_failure_line(
    paper_cycle_runtime: Any,
    session: Session,
    no_network: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    runtime = paper_cycle_runtime
    venue = Venue()
    decided(runtime, session, venue)
    deposit_after_the_fills(runtime)

    run = run_due_command(
        runtime, monkeypatch, tmp_path, venue=venue, db=session, now=OCTOBER_EXECUTION
    )

    assert run.exit_code == 1
    assert "status      : FAILED" in run.output
    assert len(run.alert_lines) == 1, run.output
    assert run.alert_lines[0].startswith("FAILED: FAILED: FILL_ADMISSION_WOULD_REGRESS: ")


def test_a_gate_refusal_between_two_orders_is_not_blocked(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    # A blocking incident opened while the batch is going out: the gate refuses
    # the second order with an OperationsError after the first reached the venue.
    from stock_screener.paper_operations import IncidentSeverity, IncidentStore

    runtime = paper_cycle_runtime

    def open_an_incident(_order: dict[str, Any]) -> None:
        IncidentStore(runtime.root).record(
            clock=runtime.clock,
            reason_code="BLOCKED_RECONCILIATION_BREAK",
            severity=IncidentSeverity.BLOCKING,
            subject="a test incident",
            account_fingerprint=runtime.account,
        )

    venue = Venue(on_order=open_an_incident)
    decided(runtime, session, venue)

    outcome = run_slot(runtime, venue=venue, db=session, now=OCTOBER_EXECUTION)

    report = outcome.report
    assert len(venue.posts) == 1
    assert str(report.status) == "FAILED"
    assert report.orders_submitted == 1
    assert report.blockers[0].startswith("BLOCKED_OPEN_INCIDENT:")
    assert "BLOCKED" not in run_states(runtime, report.run_id)


# --------------------------------------------------------------------------- #
# AC5 — an order stuck outstanding opens one blocking incident naming it
# --------------------------------------------------------------------------- #


def stuck_order(runtime: Any, db: Session) -> Venue:
    """CCC fills half, then the venue rejects the rest.

    The execution journal holds CCC `PARTIALLY_FILLED`, and the order lifecycle
    has no move from there to `REJECTED`, so CCC stays outstanding once the
    batch's fills are booked.
    """
    venue = Venue(partial={"CCC"})
    decided(runtime, db, venue)
    outcome = run_slot(runtime, venue=venue, db=db, now=OCTOBER_EXECUTION)
    assert str(outcome.report.status) == "COMPLETED_PAPER_EXECUTION", outcome.report.blockers
    venue.order_for("CCC")["status"] = "rejected"
    return venue


def stuck_incidents(runtime: Any) -> list[Any]:
    """Every incident recorded for a stuck order."""
    from stock_screener.paper_operations import IncidentStore

    return [
        incident
        for incident in IncidentStore(runtime.root).all()
        if incident.reason_code == "ORDER_STUCK_OUTSTANDING"
    ]


def journal_state_of(runtime: Any, order_id: str) -> str:
    """Where the runtime's execution journal holds one order."""
    from stock_screener.execution import ExecutionStore

    store = ExecutionStore(
        runtime.root / RUNTIME_DIRECTORY / "execution",
        generation=runtime.binding.execution_journal_generation,
    )
    return str(store.load_journal().derive().statuses[order_id].state)


def resolve(runtime: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Any, incident_id: str) -> str:
    """Resolve an incident with the real `paper-ops incident resolve`."""
    from typer.testing import CliRunner

    import stock_screener.cli as cli
    from stock_screener.cli import app

    monkeypatch.setattr(cli, "_bootstrap", FakeSettings)
    monkeypatch.chdir(tmp_path)  # the fixture's root is tmp_path / ".operations"
    result = CliRunner().invoke(
        app,
        [
            "paper-ops",
            "incident",
            "resolve",
            "--id",
            incident_id,
            "--note",
            "read the order at the venue",
        ],
    )
    assert result.exit_code == 0, result.output
    return result.output


def test_a_stuck_order_opens_one_blocking_incident(
    paper_two_month_runtime: Any, session: Session, no_network: None
) -> None:
    runtime = paper_two_month_runtime
    venue = stuck_order(runtime, session)

    run_slot(runtime, venue=venue, db=session, now=NOVEMBER_3_OBSERVATION)

    incidents = stuck_incidents(runtime)
    assert len(incidents) == 1
    assert incidents[0].blocks_submission is True
    assert str(incidents[0].severity) == "BLOCKING"


def test_the_incident_names_the_order_and_both_states(
    paper_two_month_runtime: Any, session: Session, no_network: None
) -> None:
    runtime = paper_two_month_runtime
    venue = stuck_order(runtime, session)

    run_slot(runtime, venue=venue, db=session, now=NOVEMBER_3_OBSERVATION)

    detail = stuck_incidents(runtime)[0].detail
    assert f"client order id {venue.order_for('CCC')['client_order_id']}" in detail
    assert "is rejected at the venue, read as REJECTED" in detail
    assert "the execution journal holds it PARTIALLY_FILLED" in detail


def test_the_stuck_order_is_left_where_the_lifecycle_holds_it(
    paper_two_month_runtime: Any, session: Session, no_network: None
) -> None:
    runtime = paper_two_month_runtime
    venue = stuck_order(runtime, session)

    run_slot(runtime, venue=venue, db=session, now=NOVEMBER_3_OBSERVATION)

    order_id = stuck_incidents(runtime)[0].detail.split()[1]
    assert journal_state_of(runtime, order_id) == "PARTIALLY_FILLED"


def test_the_run_that_finds_it_is_blocked_by_it(
    paper_two_month_runtime: Any, session: Session, no_network: None
) -> None:
    runtime = paper_two_month_runtime
    venue = stuck_order(runtime, session)

    outcome = run_slot(runtime, venue=venue, db=session, now=NOVEMBER_3_OBSERVATION)

    assert str(outcome.report.status) == "BLOCKED"
    assert stuck_incidents(runtime)[0].incident_id in outcome.report.incidents
    assert "NO_BLOCKING_INCIDENT: BLOCKED_OPEN_INCIDENT" in outcome.report.blockers


def test_finding_the_same_order_again_re_detects_the_same_incident(
    paper_two_month_runtime: Any, session: Session, no_network: None
) -> None:
    runtime = paper_two_month_runtime
    venue = stuck_order(runtime, session)
    run_slot(runtime, venue=venue, db=session, now=NOVEMBER_3_OBSERVATION)
    first = stuck_incidents(runtime)[0]

    run_slot(runtime, venue=venue, db=session, now=NOVEMBER_27_OBSERVATION)

    incidents = stuck_incidents(runtime)
    assert [row.incident_id for row in incidents] == [first.incident_id]
    assert len(incidents[0].history) > len(first.history)
    assert incidents[0].history[-1].note.startswith("re-detected")


def test_incident_resolve_closes_it(
    paper_two_month_runtime: Any,
    session: Session,
    no_network: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    runtime = paper_two_month_runtime
    venue = stuck_order(runtime, session)
    run_slot(runtime, venue=venue, db=session, now=NOVEMBER_3_OBSERVATION)
    incident_id = stuck_incidents(runtime)[0].incident_id

    resolve(runtime, monkeypatch, tmp_path, incident_id)

    incident = stuck_incidents(runtime)[0]
    assert str(incident.status) == "RESOLVED"
    assert incident.blocks_submission is False


def test_the_order_found_stuck_after_resolution_reopens_the_same_incident(
    paper_two_month_runtime: Any,
    session: Session,
    no_network: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    runtime = paper_two_month_runtime
    venue = stuck_order(runtime, session)
    run_slot(runtime, venue=venue, db=session, now=NOVEMBER_3_OBSERVATION)
    incident_id = stuck_incidents(runtime)[0].incident_id
    resolve(runtime, monkeypatch, tmp_path, incident_id)

    run_slot(runtime, venue=venue, db=session, now=NOVEMBER_27_OBSERVATION)

    incidents = stuck_incidents(runtime)
    assert [row.incident_id for row in incidents] == [incident_id]
    assert str(incidents[0].status) == "OPEN"
    assert incidents[0].blocks_submission is True
    assert incidents[0].history[-1].note.startswith("reopened")


def test_an_order_the_lifecycle_can_close_opens_no_incident(
    paper_two_month_runtime: Any, session: Session, no_network: None
) -> None:
    # The same half fill, expired at the close: PARTIALLY_FILLED to EXPIRED is a
    # move the lifecycle has, so the order settles and nothing is stuck.
    runtime = paper_two_month_runtime
    venue = Venue(partial={"CCC"})
    decided(runtime, session, venue)
    run_slot(runtime, venue=venue, db=session, now=OCTOBER_EXECUTION)
    venue.order_for("CCC")["status"] = "expired"

    run_slot(runtime, venue=venue, db=session, now=NOVEMBER_3_OBSERVATION)

    assert stuck_incidents(runtime) == []
