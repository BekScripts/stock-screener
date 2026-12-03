"""P1-T8 — one monthly cycle, end to end, through the production wiring.

Every piece of the cycle had tests, and no test ran the cycle. That is how
P1-T1's defect survived: every reconciliation test saw an empty book, because
nothing ever produced a filled one through the real path. These tests drive
`compose_operations` — the factory `paper-ops run-due` calls — and the real
coordinator through three scheduled sessions:

1. the month-end decision at 16:00 New York on 2026-10-30, which records a
   decision and submits nothing;
2. its execution at 09:35 on 2026-11-02, which submits the decision's orders
   and admits every fill — one order fills in two executions, one only in
   part;
3. the observation at 12:00 on 2026-11-03, whose reconciliation compares the
   held positions with the venue's and finds them equal.

The venue is an `httpx.MockTransport` under the real audited transport, so the
host lock, the headers and the request audit all stay in play. Sockets are
disabled for the whole cycle: nothing here can reach a network, a real runtime
root, a research database or a broker.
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
    from collections.abc import Iterator
    from pathlib import Path

    from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

PAPER = "https://paper-api.alpaca.markets"
PAPER_HOST = "paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
SYMBOLS: dict[int, str] = {1: "AAA", 2: "BBB", 3: "CCC"}
OPENING_CASH = Decimal("100000.00")
DECISION_SESSION = date(2026, 10, 30)
#: 16:00 New York on the last session of October: the month-end decision.
DECISION_NOW = "2026-10-30T20:00:30+00:00"
#: 09:35 New York on the next session: the decision's execution.
EXECUTION_NOW = "2026-11-02T14:35:00+00:00"
#: 12:00 New York on the session after: the first reconciliation of the fills.
OBSERVATION_NOW = "2026-11-03T17:00:30+00:00"
STEP = Decimal("0.000001")
#: The minute the scripted executions trade in, from its first second.
FILLS_FROM = datetime(2026, 11, 2, 14, 35, tzinfo=UTC)


@dataclass(frozen=True)
class Execution:
    """One scripted execution of an order.

    Attributes:
        share: How much of the order it brings the cumulative fill to, as an
            increment; a script whose shares sum to one fills the order.
        price: The execution price. Below the sizing mark, so the book can
            always fund what the venue reports.
        second: When it traded, in seconds after 14:35:00 UTC on 2026-11-02.
            `None` takes the next tick of one account-wide clock, in the order
            the executions were scripted — the in-order case.
        late: Whether it trades only when the venue is advanced with
            `trade_late`, after the execution run has read the order.
    """

    share: Decimal
    price: Decimal
    second: int | None = None
    late: bool = False


#: The in-order case P1-T8 runs. AAA fills at once; BBB fills in two
#: executions at different prices; CCC fills half and the rest expires at the
#: close. Every execution is later than the one before it.
IN_ORDER: dict[str, tuple[Execution, ...]] = {
    "AAA": (Execution(Decimal(1), Decimal("99.80")),),
    "BBB": (
        Execution(Decimal("0.4"), Decimal("99.50")),
        Execution(Decimal("0.6"), Decimal("99.70")),
    ),
    "CCC": (Execution(Decimal("0.5"), Decimal("99.60")),),
}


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
class CycleVenue:
    """A scripted Alpaca PAPER account that accepts orders and reports fills.

    It keeps its own state across the three sessions — orders, executions,
    positions and cash — so the reconciliation on the third session compares
    the book with what this venue says happened, not with a fixture. It answers
    only the paper host; a request for any other host raises inside the
    transport rather than being answered.
    """

    script: dict[str, tuple[Execution, ...]] = field(default_factory=lambda: dict(IN_ORDER))
    orders: list[dict[str, Any]] = field(default_factory=list)
    fills: list[dict[str, Any]] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)
    #: Executions scripted `late`, with the order each belongs to, until they trade.
    later: list[tuple[dict[str, Any], dict[str, Any]]] = field(default_factory=list)
    #: Executions that traded but whose activity the venue does not list yet.
    unlisted: list[dict[str, Any]] = field(default_factory=list)
    #: Quantity the venue holds beyond its own executions, per symbol: a trade
    #: nothing in this runtime made.
    extra: dict[str, Decimal] = field(default_factory=dict)
    #: Whether the venue refuses to answer about a single order (P1-T5).
    refuse_order_reads: bool = False
    #: Whether the venue refuses to list its order history (P1-T5).
    refuse_history: bool = False
    #: Symbols whose orders the history listing leaves out, though a single
    #: read still finds them (P1-T5).
    history_omits: set[str] = field(default_factory=set)
    #: Cash the venue states beyond what its executions explain (P1-T5).
    cash_offset: Decimal = Decimal(0)
    #: The identities this account trades, and the venue symbol of each. The
    #: composition sizes each at a mark of 100 (P1-T13).
    symbols: dict[int, str] = field(default_factory=lambda: dict(SYMBOLS))
    #: The pacer the runtime's transport is composed with; `None` builds the
    #: default from the settings (P1-T13).
    pacer: Any = None
    #: The clock requests arrive on, and the most the venue accepts in any
    #: trailing 60 seconds of it. Beyond that it answers 429 and does nothing,
    #: as Alpaca does (P1-T13).
    clock: Any = None
    per_minute_limit: int | None = None
    #: When each request arrived, on `clock`, and how many were refused for volume.
    arrivals: list[float] = field(default_factory=list)
    rate_limited: int = 0

    def client(self) -> httpx.Client:
        """An HTTP client whose network is this script."""
        return httpx.Client(
            base_url=PAPER, transport=httpx.MockTransport(self._handle), timeout=5.0
        )

    @property
    def mutations(self) -> list[dict[str, Any]]:
        """Every mutating request that reached the venue."""
        return [row for row in self.calls if row["method"] in {"POST", "PUT", "PATCH", "DELETE"}]

    def close_session(self) -> None:
        """Expire the day orders still working, as the venue does at the close."""
        for order in self.orders:
            if order["status"] in {"accepted", "new", "partially_filled"}:
                order["status"] = "expired"

    def trade_late(self, *, listed: bool = True) -> None:
        """Let the executions scripted `late` trade.

        Args:
            listed: Whether their activities are listed at once. False models
                the venue marking an order filled before its execution is
                queryable; `list_unlisted` lists them afterwards.
        """
        for order, row in self.later:
            filled = Decimal(order["filled_qty"]) + Decimal(row["qty"])
            order["filled_qty"] = str(filled)
            order["status"] = "filled" if filled == Decimal(order["qty"]) else "partially_filled"
            (self.fills if listed else self.unlisted).append(row)
        self.later = []

    def list_unlisted(self) -> None:
        """List the activities of executions that already traded."""
        self.fills.extend(self.unlisted)
        self.unlisted = []

    def held(self) -> dict[str, Decimal]:
        """The quantity the venue holds per symbol: every execution that traded."""
        totals: dict[str, Decimal] = dict(self.extra)
        for row in (*self.fills, *self.unlisted):
            totals[row["symbol"]] = totals.get(row["symbol"], Decimal(0)) + Decimal(row["qty"])
        return totals

    def spent(self) -> Decimal:
        """What the executions that traded cost, exactly."""
        return sum(
            (Decimal(row["qty"]) * Decimal(row["price"]) for row in (*self.fills, *self.unlisted)),
            Decimal(0),
        )

    def cash(self) -> Decimal:
        """Opening cash less what the executions cost, in cents as the venue reports it."""
        return (OPENING_CASH - self.spent() + self.cash_offset).quantize(Decimal("0.01"))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        """Answer one request, or refuse a host that is not the paper venue."""
        if request.url.host != PAPER_HOST:
            raise AssertionError(f"the cycle reached a host other than the venue: {request.url}")
        path = request.url.path
        method = request.method
        body = json.loads(request.content) if request.content else {}
        self.calls.append(
            {"method": method, "path": path, "json": body, "params": dict(request.url.params)}
        )
        if self._over_the_limit():
            self.rate_limited += 1
            return httpx.Response(429, json={"message": "too many requests"})
        if method == "POST" and path == "/v2/orders":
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
            if self.refuse_order_reads:
                return httpx.Response(403, json={"message": "forbidden"})
            wanted = request.url.params.get("client_order_id")
            for row in self.orders:
                if row["client_order_id"] == wanted:
                    return httpx.Response(200, json=row)
            return httpx.Response(404, json={"message": "order not found"})
        if path == "/v2/orders":
            if request.url.params.get("status", "all") != "open":
                return self._history(request.url.params)
            working = {"accepted", "new", "partially_filled"}
            return httpx.Response(
                200, json=[row for row in self.orders if row["status"] in working]
            )
        return httpx.Response(200, json={})

    def _over_the_limit(self) -> bool:
        """Whether this request makes more than the limit in the trailing minute.

        Every request that lands counts, a refused one included.
        """
        if self.clock is None or self.per_minute_limit is None:
            return False
        now = float(self.clock.now)
        self.arrivals.append(now)
        landed = sum(1 for arrived in self.arrivals if arrived > now - 60.0)
        return landed > self.per_minute_limit

    def _history(self, params: httpx.QueryParams) -> httpx.Response:
        """List the order history oldest first, one page at a time, as Alpaca does.

        Every order here was submitted after the epoch, so `after` filters
        nothing. `after_order_id` resumes after the named order, and is refused
        alongside a timestamp, as Alpaca refuses it.
        """
        if self.refuse_history:
            return httpx.Response(403, json={"message": "forbidden"})
        cursor = params.get("after_order_id")
        if cursor is not None and ("after" in params or "until" in params):
            return httpx.Response(422, json={"message": "after_order_id excludes after/until"})
        rows = [row for row in self.orders if row["symbol"] not in self.history_omits]
        start = 0 if cursor is None else [row["id"] for row in rows].index(cursor) + 1
        return httpx.Response(200, json=rows[start : start + int(params.get("limit", "50"))])

    def _accept(self, body: dict[str, Any]) -> dict[str, Any]:
        """Accept one order and execute it as the fill script says."""
        remote_id = f"remote-{len(self.orders) + 1}"
        symbol = str(body["symbol"])
        quantity = Decimal(str(body["qty"]))
        order = {
            "id": remote_id,
            "client_order_id": str(body["client_order_id"]),
            "symbol": symbol,
            "side": str(body["side"]),
            "qty": str(quantity),
            "filled_qty": "0",
            "status": "accepted",
            "type": "market",
            "time_in_force": "day",
        }
        reached = Decimal(0)
        cumulative = Decimal(0)
        for index, execution in enumerate(self.script[symbol], start=1):
            # Each execution brings the order to its cumulative share, so a
            # script whose shares sum to one fills the order exactly.
            cumulative += execution.share
            target = (
                quantity if cumulative == 1 else (quantity * cumulative).quantize(STEP, ROUND_DOWN)
            )
            part = target - reached
            reached = target
            # One clock across the account unless the script names the second:
            # every in-order execution is later than the one before it.
            second = execution.second if execution.second is not None else 10 + len(self.fills)
            row = {
                "id": f"exec-{remote_id}-{index}",
                "activity_type": "FILL",
                "type": "fill" if reached == quantity else "partial_fill",
                "order_id": remote_id,
                "symbol": symbol,
                "side": str(body["side"]),
                "qty": str(part),
                "price": str(execution.price),
                # A clock, not a format string: past 59 seconds the minute
                # carries, which a batch of more than 50 executions reaches.
                "transaction_time": (FILLS_FROM + timedelta(seconds=second)).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
            }
            if execution.late:
                self.later.append((order, row))
                continue
            filled = Decimal(order["filled_qty"]) + part
            order["filled_qty"] = str(filled)
            order["status"] = "filled" if filled == quantity else "partially_filled"
            self.fills.append(row)
        self.orders.append(order)
        # The venue answers the POST before anything trades.
        return {**order, "filled_qty": "0", "status": "accepted"}


def author_operator_inputs(
    root: Path, *, symbols: dict[int, str] | None = None, max_positions: int = 50
) -> None:
    """Author the risk policy and symbol mapping a runtime needs to compose.

    Test limits, deliberately wide so risk does not constrain what the cycle
    test is about. Nothing authorises them for anything, and
    `production_authorized` stays False. `symbols` defaults to `SYMBOLS`.
    """
    write_risk_policy(
        root,
        {
            "policy_id": "ALPHATRADER_PAPER",
            "policy_version": "V1",
            "max_gross_exposure": 1.0,
            "max_net_exposure": 1.0,
            "max_position_weight": 1.0,
            "max_positions": max_positions,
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
            for key, value in (symbols or SYMBOLS).items()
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


@dataclass
class SlotRun:
    """What one scheduled run produced."""

    outcome: Any
    composition: Any


@dataclass
class Cycle:
    """The three runs of one monthly cycle, and the venue they ran against."""

    runtime: Any
    venue: CycleVenue
    plans: list[Any]
    mutations_after_decision: int
    decision: SlotRun
    execution: SlotRun
    observation: SlotRun


def run_slot(runtime: Any, *, venue: CycleVenue, db: Session, now: str) -> SlotRun:
    """Compose and run the slot open at `now`, exactly as `run-due` does."""
    composition = compose_slot(runtime, venue=venue, db=db, now=now)
    try:
        outcome = composition.coordinator.run_due(
            mode=OperationsMode.EXTERNAL_PAPER, plan_and_submit=composition.planner
        )
    finally:
        composition.close()
    return SlotRun(outcome=outcome, composition=composition)


def compose_slot(runtime: Any, *, venue: CycleVenue, db: Session, now: str) -> Any:
    """Compose the slot open at `now` through the production root, without running it."""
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
        marks={f"COMPANY:{key}": Decimal("100.00") for key in venue.symbols},
        pacer=venue.pacer,
    )


def run_the_cycle(runtime: Any, db: Session, monkeypatch: pytest.MonkeyPatch) -> Cycle:
    """Decide at the month-end close, execute next morning, reconcile the day after.

    The execution plans the runtime authorises are kept as they are returned —
    observed at `plan_execution`, not altered — because the plan is not
    persisted in a form that names the book it was bound to.
    """
    from stock_screener import execution

    plans: list[Any] = []
    real_plan = execution.plan_execution

    def observe(*args: Any, **kwargs: Any) -> Any:
        plan = real_plan(*args, **kwargs)
        plans.append(plan)
        return plan

    monkeypatch.setattr(execution, "plan_execution", observe)
    author_operator_inputs(runtime.root)
    store_cross_section(db, score_date=DECISION_SESSION)
    venue = CycleVenue()
    decision = run_slot(runtime, venue=venue, db=db, now=DECISION_NOW)
    mutations_after_decision = len(venue.mutations)
    execution_run = run_slot(runtime, venue=venue, db=db, now=EXECUTION_NOW)
    venue.close_session()
    observation = run_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)
    return Cycle(
        runtime=runtime,
        venue=venue,
        plans=plans,
        mutations_after_decision=mutations_after_decision,
        decision=decision,
        execution=execution_run,
        observation=observation,
    )


def reconciliation_of(cycle: Cycle, run: SlotRun) -> dict[str, Any]:
    """The reconciliation record a run persisted."""
    path = (
        cycle.runtime.root
        / RUNTIME_DIRECTORY
        / "reconciliations"
        / f"{run.outcome.report.run_id}.json"
    )
    body: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))["result"]
    return body


def book_of(cycle: Cycle) -> Any:
    """The runtime's book, replayed under its bound accounting version."""
    from stock_screener.portfolio_accounting import PortfolioStore, replay

    binding = cycle.runtime.binding
    store = PortfolioStore(
        cycle.runtime.root / RUNTIME_DIRECTORY / "portfolio",
        accounting_version=binding.accounting_engine_version,
        generation=binding.accounting_generation,
    )
    return replay(store.load_ledger(), accounting_version=binding.accounting_engine_version)


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Refuse every socket connection for the duration of a test."""

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("the cycle opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    yield


@pytest.fixture
def cycle(
    paper_cycle_runtime: Any,
    session: Session,
    no_network: None,
    monkeypatch: pytest.MonkeyPatch,
) -> Cycle:
    """One monthly cycle, run through the production composition root."""
    return run_the_cycle(paper_cycle_runtime, session, monkeypatch)


# --------------------------------------------------------------------------- #
# AC1 — the three sessions, through the production wiring
# --------------------------------------------------------------------------- #


def test_the_month_end_decision_is_recorded_and_submits_nothing(cycle: Cycle) -> None:
    from stock_screener.paper_runtime import StrategyDecisionStore

    report = cycle.decision.outcome.report
    planner = cycle.decision.composition.planner

    assert report.status.is_success, report.blockers
    assert planner.outcome is not None
    assert planner.outcome.strategy_outcome == "DECISION"
    assert StrategyDecisionStore(cycle.runtime.root).require("2026-10-30").decision.decision_id
    assert cycle.mutations_after_decision == 0


def test_the_next_session_submits_the_decisions_orders(cycle: Cycle) -> None:
    report = cycle.execution.outcome.report
    planner = cycle.execution.composition.planner

    assert str(report.status) == "COMPLETED_PAPER_EXECUTION", report.blockers
    assert planner.outcome is not None
    assert planner.outcome.strategy_outcome == "EXECUTED"
    assert planner.outcome.orders_submitted == 3
    assert sorted(row["json"]["symbol"] for row in cycle.venue.mutations) == ["AAA", "BBB", "CCC"]


def test_every_execution_is_admitted_including_partial_fills(cycle: Cycle) -> None:
    from stock_screener.execution import ExecutionStore

    binding = cycle.runtime.binding
    store = ExecutionStore(
        cycle.runtime.root / RUNTIME_DIRECTORY / "execution",
        generation=binding.execution_journal_generation,
    )
    applied = [
        str(getattr(row.event, "fill_id", ""))
        for row in store.load_journal().records
        if str(row.event.event_type) == "FILL_APPLIED"
    ]
    partials = [row for row in cycle.venue.fills if row["type"] == "partial_fill"]

    assert store.verify()["verified"] is True
    assert len(partials) == 2
    assert len(set(applied)) == len(cycle.venue.fills) == 4


def test_the_book_holds_exactly_what_the_venue_filled(cycle: Cycle) -> None:
    state = book_of(cycle)
    held = {
        SYMBOLS[int(identity_id)]: position.quantity
        for (_kind, identity_id), position in state.positions.items()
    }
    venue = cycle.venue.held()

    assert held == venue
    ordered = {row["symbol"]: Decimal(row["qty"]) for row in cycle.venue.orders}
    assert held["CCC"] < ordered["CCC"], "the partially filled order must hold less"


def test_the_session_after_reconciles_the_held_positions(cycle: Cycle) -> None:
    result = reconciliation_of(cycle, cycle.observation)

    assert result["verdict"] == "RECONCILED", result
    assert result["positions_compared"] == 3
    assert result["position_breaks"] == []
    assert result["position_comparison"] == "BY_SECURITY_THROUGH_SYMBOL_MAPPING"
    assert result["runtime_open_orders"] == 0


def test_the_session_after_observes_successfully(cycle: Cycle) -> None:
    report = cycle.observation.outcome.report

    assert report.status.is_success, report.blockers
    assert len(cycle.venue.mutations) == 3, "the observation must not submit anything"


# --------------------------------------------------------------------------- #
# AC2 — one accounting version on the runtime path
# --------------------------------------------------------------------------- #


def test_every_runtime_replay_uses_the_bindings_accounting_version(
    paper_cycle_runtime: Any,
    session: Session,
    no_network: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A replay under `paper_runtime/` that drops the version replays under V1,
    # the default, while the binding, the plan and the execution engine all say
    # V2. The fingerprints then describe two different books.
    import inspect

    from stock_screener import portfolio_accounting

    real = portfolio_accounting.replay
    seen: list[tuple[str, Any]] = []

    def spy(*args: Any, **kwargs: Any) -> Any:
        caller = inspect.stack()[1].filename
        if "/paper_runtime/" in caller.replace("\\", "/"):
            seen.append((caller, kwargs.get("accounting_version")))
        return real(*args, **kwargs)

    monkeypatch.setattr(portfolio_accounting, "replay", spy)
    run_the_cycle(paper_cycle_runtime, session, monkeypatch)

    expected = paper_cycle_runtime.binding.accounting_engine_version
    assert seen, "the cycle replayed nothing on the runtime path"
    assert {caller.rsplit("/", 1)[-1] for caller, _ in seen} >= {
        "submission.py",
        "environment.py",
    }
    assert [row for row in seen if str(row[1]) != expected] == []


def test_the_plan_binds_the_book_under_the_bindings_accounting_version(
    cycle: Cycle,
) -> None:
    # The plan says its book is V2. Its fingerprint must be the V2 one, or the
    # plan's label and its digest describe two different books, and any
    # comparison with a V2 replay — the execution engine's, the fill
    # admission's — reads as drift that never happened.
    from stock_screener import portfolio_accounting as accounting

    binding = cycle.runtime.binding
    store = accounting.PortfolioStore(
        cycle.runtime.root / RUNTIME_DIRECTORY / "portfolio",
        accounting_version=binding.accounting_engine_version,
        generation=binding.accounting_generation,
    )
    ledger = store.load_ledger()
    before_fills = len(ledger) - len(cycle.venue.fills)
    under_binding = accounting.state_fingerprint(
        accounting.replay(
            ledger,
            through_sequence=before_fills,
            accounting_version=binding.accounting_engine_version,
        )
    )
    under_default = accounting.state_fingerprint(
        accounting.replay(ledger, through_sequence=before_fills)
    )

    assert under_binding != under_default, "the version must be part of the fingerprint"
    assert len(cycle.plans) == 1
    plan = cycle.plans[0]
    assert plan.book.accounting_engine_version == binding.accounting_engine_version
    assert plan.book.accounting_state_fingerprint == under_binding


# --------------------------------------------------------------------------- #
# AC3 — no network
# --------------------------------------------------------------------------- #


def test_the_cycle_only_ever_addresses_the_scripted_paper_venue(cycle: Cycle) -> None:
    assert cycle.venue.calls, "the venue was never asked anything"
    assert {row["path"].split("/")[1] for row in cycle.venue.calls} == {"v2"}


def test_the_venue_fake_refuses_any_other_host() -> None:
    venue = CycleVenue()

    with venue.client() as client, pytest.raises(AssertionError, match="other than the venue"):
        client.get("https://api.alpaca.markets/v2/account")
    assert venue.calls == []


# =========================================================================== #
# P1-T10 — every fill admitted once, in execution-time order, even when late
# =========================================================================== #
#
# The same venue, scripted two other ways. Interleaved: AAA fills in two
# executions either side of BBB's. Late: AAA's second execution trades only
# after the execution run has read the order, so that run cannot settle the
# batch and a later run must.

#: 12:00 New York on the execution session: the first run after the execution.
MIDDAY_NOW = "2026-11-02T17:00:30+00:00"

#: AAA's first execution, then BBB's, then AAA's second, then CCC's.
INTERLEAVED: dict[str, tuple[Execution, ...]] = {
    "AAA": (
        Execution(Decimal("0.5"), Decimal("99.80"), second=10),
        Execution(Decimal("0.5"), Decimal("99.90"), second=30),
    ),
    "BBB": (Execution(Decimal(1), Decimal("99.50"), second=20),),
    "CCC": (Execution(Decimal(1), Decimal("99.60"), second=40),),
}

#: As interleaved, but AAA's second execution trades after the execution run.
LATE: dict[str, tuple[Execution, ...]] = {
    **INTERLEAVED,
    "AAA": (
        Execution(Decimal("0.5"), Decimal("99.80"), second=10),
        Execution(Decimal("0.5"), Decimal("99.90"), second=50, late=True),
    ),
}


def executed_with(
    runtime: Any, db: Session, script: dict[str, tuple[Execution, ...]]
) -> tuple[CycleVenue, SlotRun]:
    """Decide at the month-end close and execute next morning against `script`."""
    author_operator_inputs(runtime.root)
    store_cross_section(db, score_date=DECISION_SESSION)
    venue = CycleVenue(script=script)
    run_slot(runtime, venue=venue, db=db, now=DECISION_NOW)
    return venue, run_slot(runtime, venue=venue, db=db, now=EXECUTION_NOW)


def recorded_reconciliation(runtime: Any, run: SlotRun) -> dict[str, Any]:
    """The reconciliation record a run persisted."""
    path = (
        runtime.root / RUNTIME_DIRECTORY / "reconciliations" / f"{run.outcome.report.run_id}.json"
    )
    body: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))["result"]
    return body


def ledger_of(runtime: Any) -> Any:
    """The runtime's accounting store and its ledger."""
    from stock_screener.portfolio_accounting import PortfolioStore

    store = PortfolioStore(
        runtime.root / RUNTIME_DIRECTORY / "portfolio",
        accounting_version=runtime.binding.accounting_engine_version,
        generation=runtime.binding.accounting_generation,
    )
    return store, store.load_ledger()


def booked_fills(runtime: Any) -> list[Any]:
    """The fill events in the book, in ledger order."""
    _store, ledger = ledger_of(runtime)
    return [row.event for row in ledger.records if str(row.event.event_type) == "FILL"]


def decision_status(runtime: Any) -> str:
    """The month-end decision's lifecycle status."""
    from stock_screener.paper_runtime import StrategyDecisionStore

    return str(StrategyDecisionStore(runtime.root).require("2026-10-30").status)


@pytest.fixture
def late_batch(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> tuple[Any, Session, CycleVenue, SlotRun]:
    """A batch whose AAA order is still working when the execution run reads it."""
    venue, execution_run = executed_with(paper_cycle_runtime, session, LATE)
    return paper_cycle_runtime, session, venue, execution_run


# -- AC1: interleaved partial fills across orders --------------------------- #


def test_interleaved_partial_fills_are_admitted_in_execution_time_order(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    venue, _run = executed_with(paper_cycle_runtime, session, INTERLEAVED)

    booked = [(event.effective_at, event.event_id) for event in booked_fills(paper_cycle_runtime)]

    assert [time for time, _ in booked] == [
        "2026-11-02T14:35:10Z",
        "2026-11-02T14:35:20Z",
        "2026-11-02T14:35:30Z",
        "2026-11-02T14:35:40Z",
    ]
    assert len(booked) == len(venue.fills) == 4


def test_a_batch_with_interleaved_fills_completes_its_execution_run(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    _venue, execution_run = executed_with(paper_cycle_runtime, session, INTERLEAVED)
    report = execution_run.outcome.report

    assert str(report.status) == "COMPLETED_PAPER_EXECUTION", report.blockers
    assert decision_status(paper_cycle_runtime) == "EXECUTION_COMPLETED"


# -- AC2 and AC3: a fill that arrives after the execution run's read ------- #


def test_a_batch_with_a_working_order_admits_nothing_yet(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    runtime, _db, venue, execution_run = late_batch

    assert str(execution_run.outcome.report.status) == "COMPLETED_PAPER_EXECUTION"
    assert len(venue.fills) == 3, "AAA's first execution, BBB's and CCC's traded"
    assert booked_fills(runtime) == []
    assert decision_status(runtime) == "EXECUTION_SUBMITTED"


def test_between_runs_the_unsettled_orders_are_pending_not_breaks(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    runtime, db, venue, _run = late_batch

    midday = run_slot(runtime, venue=venue, db=db, now=MIDDAY_NOW)
    result = recorded_reconciliation(runtime, midday)

    assert result["verdict"] == "PENDING_SETTLEMENT", {
        key: result[key]
        for key in (
            "unexpected_remote_orders",
            "runtime_open_orders",
            "position_breaks",
            "blocking_reasons",
            "unresolved_submissions",
        )
    }
    assert result["may_execute"] is True
    assert result["position_breaks"] == []
    assert result["positions_pending_settlement"] == 3
    assert len(result["pending_settlement_orders"]) == 3
    assert {
        order for row in result["pending_position_findings"] for order in row["pending_orders"]
    } == set(result["pending_settlement_orders"])
    assert midday.outcome.report.status.is_success, midday.outcome.report.blockers


def test_the_runtimes_own_working_order_is_not_counted_as_foreign(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    # AAA's order is still working at midday. It was matched against the
    # runtime id, which no derived client id starts with, so it read as an
    # order somebody else placed and blocked as unexpected.
    runtime, db, venue, _run = late_batch

    result = recorded_reconciliation(runtime, run_slot(runtime, venue=venue, db=db, now=MIDDAY_NOW))

    assert result["runtime_open_orders"] == 1
    assert result["unexpected_remote_orders"] == 0


def test_a_fill_reported_after_the_execution_run_is_admitted_by_a_later_run(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    runtime, db, venue, _run = late_batch
    run_slot(runtime, venue=venue, db=db, now=MIDDAY_NOW)

    venue.trade_late()
    venue.close_session()
    observation = run_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)

    booked = booked_fills(runtime)
    assert len(booked) == len(venue.fills) == 4
    assert [event.effective_at for event in booked] == sorted(
        event.effective_at for event in booked
    )
    assert decision_status(runtime) == "EXECUTION_COMPLETED"
    result = recorded_reconciliation(runtime, observation)
    assert result["verdict"] == "RECONCILED", result
    assert result["positions_compared"] == 3


def test_an_order_filled_before_its_execution_is_listed_stays_pending(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    # The venue marks an order filled before the execution is queryable. One
    # read of the activities is never proof that nothing else filled.
    runtime, db, venue, _run = late_batch
    venue.trade_late(listed=False)

    midday = run_slot(runtime, venue=venue, db=db, now=MIDDAY_NOW)

    assert booked_fills(runtime) == []
    assert recorded_reconciliation(runtime, midday)["verdict"] == "PENDING_SETTLEMENT"


def test_a_difference_the_pending_orders_cannot_explain_is_a_break(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    runtime, db, venue, _run = late_batch
    bought = Decimal(next(row["qty"] for row in venue.orders if row["symbol"] == "BBB"))
    venue.extra["BBB"] = bought  # twice what the order could have bought

    midday = run_slot(runtime, venue=venue, db=db, now=MIDDAY_NOW)
    result = recorded_reconciliation(runtime, midday)

    assert result["verdict"] == "BREAKS_BLOCKING", result
    assert [row["subject"] for row in result["position_breaks"]] == ["COMPANY:2"]


def test_once_every_order_is_terminal_a_remaining_difference_blocks(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    runtime, db, venue, _run = late_batch
    venue.trade_late()
    venue.close_session()
    run_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)

    venue.extra["AAA"] = Decimal("0.5")
    composition = compose_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)
    try:
        result = composition.environment.reconcile()
    finally:
        composition.close()

    assert result["pending_settlement_orders"] == []
    assert result["verdict"] == "BREAKS_BLOCKING"
    assert result["position_quantity_mismatches"] == 1


def test_a_submitted_decision_is_not_recorded_as_a_missed_execution(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    # `run-due` expires every open decision whose execution window has closed
    # before it runs a slot. A decision whose orders reached the venue in the
    # window was not missed; its batch has not settled yet.
    from stock_screener.paper_runtime import expire_pending_executions

    runtime, _db, _venue, _run = late_batch

    misses = expire_pending_executions(runtime.root, schedule=runtime.schedule, now=MIDDAY_NOW)

    assert misses == ()
    assert decision_status(runtime) == "EXECUTION_SUBMITTED"


# -- AC4: no fill admitted twice -------------------------------------------- #


def test_no_fill_is_admitted_twice_across_any_number_of_runs(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    from stock_screener.paper_operations.run_journal import OperationsRunJournal

    runtime, db, venue, _run = late_batch
    run_slot(runtime, venue=venue, db=db, now=MIDDAY_NOW)
    venue.trade_late()
    venue.close_session()
    run_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)
    for _ in range(3):
        composition = compose_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)
        try:
            composition.submit.settle(binding=runtime.binding, run_id="again", now=OBSERVATION_NOW)
        finally:
            composition.close()

    admitted = [
        dict(entry.evidence)["provider_execution_id"]
        for entry in OperationsRunJournal(runtime.root).entries()
        if str(entry.event_type) == "FILL_INGESTED"
        and dict(entry.evidence).get("admission_result") == "ADMITTED"
    ]
    assert len(booked_fills(runtime)) == len(venue.fills) == 4
    assert sorted(admitted) == sorted(row["id"] for row in venue.fills)


# -- AC5: a fill that would still regress ----------------------------------- #


def _deposit_after_the_fills(runtime: Any) -> None:
    """Book a cash deposit timed after every execution of the batch."""
    from stock_screener.portfolio_accounting import (
        CashFlowDirection,
        EventType,
        ExternalCashFlowEvent,
    )

    store, ledger = ledger_of(runtime)
    store.commit(
        ledger,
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


def test_a_fill_that_would_regress_blocks_the_run_and_leaves_the_book_unchanged(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    runtime, db, venue, _run = late_batch
    _deposit_after_the_fills(runtime)
    _store, before = ledger_of(runtime)
    venue.trade_late()
    venue.close_session()

    observation = run_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)

    _store, after = ledger_of(runtime)
    assert str(observation.outcome.report.status) == "BLOCKED"
    assert after.head_hash == before.head_hash
    assert booked_fills(runtime) == []
    reasons = recorded_reconciliation(runtime, observation)["blocking_reasons"]
    assert any("FILL_ADMISSION_WOULD_REGRESS" in reason for reason in reasons), reasons


def test_settlement_refuses_a_regressing_batch_by_name(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    from stock_screener.paper_runtime import Code, RuntimeBindingError

    runtime, db, venue, _run = late_batch
    _deposit_after_the_fills(runtime)
    venue.trade_late()
    composition = compose_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)
    try:
        with pytest.raises(RuntimeBindingError) as refusal:
            composition.submit.settle(binding=runtime.binding, run_id="settle", now=OBSERVATION_NOW)
    finally:
        composition.close()

    assert refusal.value.code == Code.FILL_ADMISSION_WOULD_REGRESS


# -- settlement holds the run lease ----------------------------------------- #


def _execution_journal_head(runtime: Any) -> str:
    """The runtime execution journal's head hash."""
    from stock_screener.execution import ExecutionStore

    store = ExecutionStore(
        runtime.root / RUNTIME_DIRECTORY / "execution",
        generation=runtime.binding.execution_journal_generation,
    )
    return str(store.load_journal().head_hash)


def test_a_run_settles_nothing_while_another_run_holds_the_lease(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    # The ledger and the execution journal have no file lock of their own; the
    # lease is what stops two processes appending the same fill.
    from stock_screener.paper_operations import RunLeaseStore

    runtime, db, venue, _run = late_batch
    venue.trade_late()
    venue.close_session()
    RunLeaseStore(runtime.root).acquire(
        run_id="another-run", account_binding_fingerprint=runtime.account, clock=runtime.clock
    )
    _store, before = ledger_of(runtime)
    journal_before = _execution_journal_head(runtime)

    observation = run_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)

    _store, after = ledger_of(runtime)
    report = observation.outcome.report
    assert after.head_hash == before.head_hash
    assert _execution_journal_head(runtime) == journal_before
    assert str(report.status) == "BLOCKED"
    assert "NO_OVERLAPPING_RUN: RUN_ALREADY_ACTIVE" in report.blockers


def test_a_settling_run_releases_the_lease_it_took(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    from stock_screener.paper_operations import RunLeaseStore

    runtime, db, venue, _run = late_batch
    venue.trade_late()
    venue.close_session()

    run_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)

    assert len(booked_fills(runtime)) == 4
    assert RunLeaseStore(runtime.root).held_by() is None


# -- no new plan over an unsettled batch ------------------------------------ #


class _PermitAll:
    """A submission gate that permits every order; never consulted here."""

    def require(self, *, context: str, expected_account: str) -> None:
        """Permit."""


def test_an_execution_over_an_unsettled_batch_is_refused_and_sends_nothing(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    # AAA's order is still working, so the earlier batch is outstanding. A new
    # plan sized now would be sized against a book short of what the venue
    # already filled.
    from stock_screener.paper_runtime import Code, RuntimeBindingError, StrategyDecisionStore

    runtime, db, venue, _run = late_batch
    decision = StrategyDecisionStore(runtime.root).require("2026-10-30").decision
    posts_before = len(venue.mutations)
    _store, before = ledger_of(runtime)

    composition = compose_slot(runtime, venue=venue, db=db, now=EXECUTION_NOW)
    try:
        with pytest.raises(RuntimeBindingError) as refusal:
            composition.submit(
                decision=decision,
                gate=_PermitAll(),
                account=runtime.account,
                run_id="a-later-execution",
                now=EXECUTION_NOW,
                binding=runtime.binding,
                mode=OperationsMode.EXTERNAL_PAPER,
            )
    finally:
        composition.close()

    _store, after = ledger_of(runtime)
    assert refusal.value.code == Code.FILLS_AWAITING_SETTLEMENT
    assert len(venue.mutations) == posts_before
    assert after.head_hash == before.head_hash


# =========================================================================== #
# P1-T5 — the execution journal compared with the venue, order by order
# =========================================================================== #
#
# The execution journal records every order before it is sent and every
# execution its settlement admits. Every reconciliation now compares those with
# what the venue says about each order, through the reviewed `order_breaks`, in
# place of `NOT_AVAILABLE_REQUIRES_DURABLE_ORDER_RECORD`.

#: AAA and BBB fill in full; CCC is acknowledged, never trades, and expires.
UNTRADED_CCC: dict[str, tuple[Execution, ...]] = {**INTERLEAVED, "CCC": ()}


def settled_with(
    runtime: Any, db: Session, script: dict[str, tuple[Execution, ...]]
) -> tuple[CycleVenue, SlotRun]:
    """Decide, execute against `script`, close the session, settle the next day."""
    venue, _run = executed_with(runtime, db, script)
    venue.close_session()
    return venue, run_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)


def reconcile_now(
    runtime: Any, *, venue: CycleVenue, db: Session, before: Any = None
) -> dict[str, Any]:
    """The runtime's own reconciliation, composed through the production root.

    Args:
        runtime: The runtime.
        venue: The scripted venue.
        db: The research session.
        before: Run after composing and before reconciling, to change what is
            on disk without composition refusing it first.

    Returns:
        What `reconcile` returned.
    """
    composition = compose_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)
    try:
        if before is not None:
            before()
        result: dict[str, Any] = composition.environment.reconcile()
    finally:
        composition.close()
    return result


def order_id_for(runtime: Any, symbol: str) -> str:
    """The local order id the execution journal holds for one symbol's order."""
    from stock_screener.execution import ExecutionStore

    identity = next(key for key, value in SYMBOLS.items() if value == symbol)
    store = ExecutionStore(
        runtime.root / RUNTIME_DIRECTORY / "execution",
        generation=runtime.binding.execution_journal_generation,
    )
    return next(
        order_id
        for order_id, status in store.load_journal().derive().statuses.items()
        if int(status.order.identity.identity_id) == identity
    )


def venue_order(venue: CycleVenue, symbol: str) -> dict[str, Any]:
    """The venue's own record of one symbol's order."""
    return next(row for row in venue.orders if row["symbol"] == symbol)


def record_intent(runtime: Any, *, order_id: str, recorded_at: str) -> None:
    """Record a submission intent, as the adapter does before a request."""
    from stock_screener.execution import OrderSide
    from stock_screener.execution.external import (
        SubmissionIntent,
        SubmissionIntentLog,
        client_order_id_for,
    )

    SubmissionIntentLog(runtime.root / "submissions").record_intent(
        SubmissionIntent(
            order_id=order_id,
            client_order_id=client_order_id_for(order_id),
            execution_plan_id="another-plan",
            binding_fingerprint="b" * 64,
            symbol="AAA",
            side=OrderSide.BUY,
            quantity=Decimal(1),
            recorded_at=recorded_at,
        )
    )


def codes(result: dict[str, Any]) -> list[tuple[str, str]]:
    """Each journal break's code and subject."""
    return [(row["code"], row["subject"]) for row in result["journal_breaks"]]


# -- AC1: a verdict, not NOT_AVAILABLE; a clean run is RECONCILED ----------- #


def test_a_settled_execution_reports_the_journal_comparison_reconciled(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    _venue, observation = settled_with(paper_cycle_runtime, session, INTERLEAVED)

    result = recorded_reconciliation(paper_cycle_runtime, observation)

    assert result["journal_comparison"] == "RECONCILED", result["journal_breaks"]
    assert result["journal_orders_compared"] == 3
    assert result["journal_breaks"] == []
    assert result["journal_blocking_reasons"] == []
    assert result["verdict"] == "RECONCILED"
    assert result["may_execute"] is True


def test_a_runtime_that_has_sent_nothing_compares_no_orders_and_reconciles(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    author_operator_inputs(paper_cycle_runtime.root)
    store_cross_section(session, score_date=DECISION_SESSION)
    decision = run_slot(paper_cycle_runtime, venue=CycleVenue(), db=session, now=DECISION_NOW)

    result = recorded_reconciliation(paper_cycle_runtime, decision)

    assert result["journal_comparison"] == "RECONCILED"
    assert result["journal_orders_compared"] == 0
    assert result["journal_source"] == "RUNTIME_EXECUTION_JOURNAL"


# -- AC2: the venue reporting more filled than the journal ------------------ #


def test_a_venue_fill_beyond_the_journal_on_a_settled_order_blocks(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    # CCC filled half and expired; the journal settled it at half. The venue
    # now says three quarters of it filled.
    venue, _run = settled_with(paper_cycle_runtime, session, IN_ORDER)
    order = venue_order(venue, "CCC")
    order["filled_qty"] = str((Decimal(order["qty"]) * Decimal("0.75")).quantize(STEP))

    result = reconcile_now(paper_cycle_runtime, venue=venue, db=session)

    assert result["journal_comparison"] == "BREAKS_BLOCKING"
    assert codes(result) == [
        ("REMOTE_FILL_MISSING_LOCAL", order_id_for(paper_cycle_runtime, "CCC"))
    ]
    assert result["position_breaks"] == [], "the positions agree; only the journal differs"
    assert result["verdict"] == "BREAKS_BLOCKING"
    assert result["may_execute"] is False


# -- AC3: a local order the venue does not know ----------------------------- #


def test_an_acknowledged_order_the_venue_does_not_know_blocks(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    # CCC was acknowledged and never traded, so the reviewed comparison alone
    # would not notice the venue losing it.
    venue, _run = settled_with(paper_cycle_runtime, session, UNTRADED_CCC)
    venue.orders.remove(venue_order(venue, "CCC"))

    result = reconcile_now(paper_cycle_runtime, venue=venue, db=session)

    assert codes(result) == [("REMOTE_ORDER_NOT_FOUND", order_id_for(paper_cycle_runtime, "CCC"))]
    assert result["journal_breaks"][0]["severity"] == "BLOCKING"
    assert result["may_execute"] is False


def test_a_filled_order_the_venue_does_not_know_blocks(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    venue, _run = settled_with(paper_cycle_runtime, session, INTERLEAVED)
    venue.orders.remove(venue_order(venue, "AAA"))

    result = reconcile_now(paper_cycle_runtime, venue=venue, db=session)

    assert codes(result) == [
        ("LOCAL_FILL_MISSING_REMOTE", order_id_for(paper_cycle_runtime, "AAA"))
    ]
    assert result["may_execute"] is False


# -- AC4: a missing or tampered record is never "no orders" ----------------- #


def _edit_a_record(execution: Path) -> None:
    """Change one journal record's content without restamping its hash."""
    record = sorted((execution / "journal").glob("*.json"))[0]
    body = json.loads(record.read_text(encoding="utf-8"))
    body["event"]["occurred_at"] = "2026-11-02T14:35:01+00:00"
    record.write_text(json.dumps(body), encoding="utf-8")


def _remove_the_tail(execution: Path) -> None:
    """Delete the newest journal record, leaving the anchor that witnessed it."""
    sorted((execution / "journal").glob("*.json"))[-1].unlink()


def _remove_the_journal_and_its_anchor(execution: Path) -> None:
    """Delete every record and the head anchor, keeping the lineage marker."""
    import shutil

    shutil.rmtree(execution / "journal")
    (execution / "head.json").unlink()


def _remove_the_store(execution: Path) -> None:
    """Delete the whole execution store, lineage marker included."""
    import shutil

    shutil.rmtree(execution)


@pytest.mark.parametrize(
    ("tamper", "named"),
    [
        (_edit_a_record, "failed its chain check"),
        (_remove_the_tail, "TRUNCATION_DETECTED"),
        (_remove_the_journal_and_its_anchor, "the execution journal does not hold"),
        (_remove_the_store, "lineage marker is missing"),
    ],
)
def test_a_missing_or_tampered_order_record_blocks(
    paper_cycle_runtime: Any, session: Session, no_network: None, tamper: Any, named: str
) -> None:
    venue, _run = settled_with(paper_cycle_runtime, session, INTERLEAVED)
    execution = paper_cycle_runtime.root / RUNTIME_DIRECTORY / "execution"

    result = reconcile_now(
        paper_cycle_runtime, venue=venue, db=session, before=lambda: tamper(execution)
    )

    assert result["journal_comparison"] == "BREAKS_BLOCKING"
    assert any(named in reason for reason in result["journal_blocking_reasons"]), result[
        "journal_blocking_reasons"
    ]
    assert any(reason.startswith("journal comparison: ") for reason in result["blocking_reasons"])
    assert result["may_execute"] is False


def test_a_venue_that_cannot_be_asked_about_an_order_blocks(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    # The history lists none of the three, so each is asked about by itself,
    # and the venue refuses every one of those reads.
    venue, _run = settled_with(paper_cycle_runtime, session, INTERLEAVED)
    venue.history_omits = {"AAA", "BBB", "CCC"}
    venue.refuse_order_reads = True

    result = reconcile_now(paper_cycle_runtime, venue=venue, db=session)

    assert result["journal_comparison"] == "BREAKS_BLOCKING"
    assert len(result["journal_blocking_reasons"]) == 3
    assert all(
        "could not be asked about order" in reason for reason in result["journal_blocking_reasons"]
    )
    assert result["may_execute"] is False


def _comparison_reads(venue: CycleVenue) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The order history pages and the single-order reads the venue answered."""
    pages = [
        call
        for call in venue.calls
        if call["path"] == "/v2/orders"
        and call["method"] == "GET"
        and call["params"].get("status") == "all"
    ]
    singles = [call for call in venue.calls if call["path"] == "/v2/orders:by_client_order_id"]
    return pages, singles


def test_a_reconciliation_lists_the_history_once_and_asks_about_no_listed_order(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    venue, _run = settled_with(paper_cycle_runtime, session, INTERLEAVED)

    result = reconcile_now(paper_cycle_runtime, venue=venue, db=session, before=venue.calls.clear)

    pages, singles = _comparison_reads(venue)
    assert result["journal_comparison"] == "RECONCILED"
    assert [page["params"] for page in pages] == [
        {
            "status": "all",
            "direction": "asc",
            "limit": "500",
            "after": paper_cycle_runtime.binding.bootstrap_epoch,
        }
    ]
    assert singles == []


def test_an_order_the_history_does_not_list_is_asked_about_by_itself(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    venue, _run = settled_with(paper_cycle_runtime, session, INTERLEAVED)
    venue.history_omits = {"CCC"}

    result = reconcile_now(paper_cycle_runtime, venue=venue, db=session, before=venue.calls.clear)

    _pages, singles = _comparison_reads(venue)
    assert result["journal_comparison"] == "RECONCILED", result["journal_blocking_reasons"]
    assert [call["params"] for call in singles] == [
        {"client_order_id": _client_id(order_id_for(paper_cycle_runtime, "CCC"))}
    ]


def test_an_order_history_that_cannot_be_read_blocks_without_asking_order_by_order(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    venue, _run = settled_with(paper_cycle_runtime, session, INTERLEAVED)
    venue.refuse_history = True

    result = reconcile_now(paper_cycle_runtime, venue=venue, db=session, before=venue.calls.clear)

    _pages, singles = _comparison_reads(venue)
    assert result["journal_comparison"] == "BREAKS_BLOCKING"
    assert any(
        "order history since the bootstrap epoch could not be read" in reason
        for reason in result["journal_blocking_reasons"]
    ), result["journal_blocking_reasons"]
    assert result["may_execute"] is False
    assert singles == []


def test_a_submission_since_the_epoch_the_journal_lacks_blocks(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    venue, _run = settled_with(paper_cycle_runtime, session, INTERLEAVED)
    record_intent(paper_cycle_runtime, order_id="unjournaled-1", recorded_at=EXECUTION_NOW)

    result = reconcile_now(paper_cycle_runtime, venue=venue, db=session)

    assert result["journal_comparison"] == "BREAKS_BLOCKING"
    assert any("unjournaled-1" in reason for reason in result["journal_blocking_reasons"])


def test_a_submission_from_before_the_epoch_is_not_this_runtimes(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    # The P2.2E canary's order predates the runtime's book: historical
    # evidence, not an order the runtime's journal should hold. Its intent is
    # recorded with a resolution, as the canary's was.
    from stock_screener.execution.external import SubmissionIntentLog, SubmissionOutcome

    venue, _run = settled_with(paper_cycle_runtime, session, INTERLEAVED)
    before = datetime.fromisoformat(paper_cycle_runtime.binding.bootstrap_epoch).replace(year=2025)
    record_intent(paper_cycle_runtime, order_id="canary-1", recorded_at=before.isoformat())
    SubmissionIntentLog(paper_cycle_runtime.root / "submissions").record_resolution(
        _client_id("canary-1"),
        outcome=SubmissionOutcome.REMOTE_CONFIRMED,
        remote_order_id="remote-c",
    )

    result = reconcile_now(paper_cycle_runtime, venue=venue, db=session)

    assert result["journal_comparison"] == "RECONCILED", result["journal_blocking_reasons"]
    assert result["may_execute"] is True


def _client_id(order_id: str) -> str:
    """The client order id derived for a local order id."""
    from stock_screener.execution.external import client_order_id_for

    return client_order_id_for(order_id)


# -- AC5: partial fills across two sessions --------------------------------- #


def test_between_sessions_an_unsettled_partial_fill_is_pending_in_the_journal(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    # AAA has half filled at the venue; nothing of the batch is in the journal
    # yet, because a batch settles only once every order of it is terminal.
    runtime, db, venue, _run = late_batch

    result = recorded_reconciliation(runtime, run_slot(runtime, venue=venue, db=db, now=MIDDAY_NOW))

    assert result["journal_comparison"] == "PENDING_SETTLEMENT", result["journal_breaks"]
    assert result["journal_breaks"] == []
    assert {row["subject"] for row in result["journal_pending_findings"]} == set(
        result["pending_settlement_orders"]
    )
    assert result["may_execute"] is True


def test_partial_fills_completed_the_next_session_reconcile_the_journal(
    late_batch: tuple[Any, Session, CycleVenue, SlotRun],
) -> None:
    runtime, db, venue, _run = late_batch
    run_slot(runtime, venue=venue, db=db, now=MIDDAY_NOW)
    venue.trade_late()
    venue.close_session()

    result = recorded_reconciliation(
        runtime, run_slot(runtime, venue=venue, db=db, now=OBSERVATION_NOW)
    )

    assert result["journal_comparison"] == "RECONCILED", result["journal_breaks"]
    assert result["journal_pending_findings"] == []
    assert result["verdict"] == "RECONCILED"


def test_an_order_that_expired_part_filled_carries_the_reviewed_warning_only(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    # CCC filled half and expired, and the journal agrees. The reviewed
    # comparison reports an order that ended with quantity outstanding as a
    # warning; it does not block.
    _venue, observation = settled_with(paper_cycle_runtime, session, IN_ORDER)

    result = recorded_reconciliation(paper_cycle_runtime, observation)

    assert result["journal_comparison"] == "BREAKS_WARNING"
    assert codes(result) == [("REMOTE_ORDER_MISMATCH", order_id_for(paper_cycle_runtime, "CCC"))]
    assert result["verdict"] == "RECONCILED"
    assert result["may_execute"] is True


# -- cash is reported by nobody here, and blocks nothing -------------------- #


def test_a_cash_difference_at_the_venue_does_not_block(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    venue, _run = settled_with(paper_cycle_runtime, session, INTERLEAVED)
    venue.cash_offset = Decimal("1.00")

    result = reconcile_now(paper_cycle_runtime, venue=venue, db=session)

    assert result["journal_comparison"] == "RECONCILED"
    assert result["may_execute"] is True


# =========================================================================== #
# P1-T13 — a batch of 200 against a venue that refuses more than 200 a minute
# =========================================================================== #
#
# Alpaca answers 429 once an account sends more than 200 requests in a minute,
# and a 429 on an order submission leaves the order unresolved. The runtime now
# paces every request under a budget of 180 a minute. Here the venue enforces
# its limit on a fake clock the pacer sleeps on, so nothing really waits.

#: The batch: the top decile of 2,000 stored names.
PACED_BATCH = 200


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


def paced_venue() -> tuple[CycleVenue, PacingClock]:
    """A venue trading 200 names, each filling at once, that refuses over 200 a minute."""
    from stock_screener.execution.external import RequestPacer

    clock = PacingClock()
    symbols = {key: f"P{key:03d}" for key in range(1, PACED_BATCH + 1)}
    venue = CycleVenue(
        script={symbol: (Execution(Decimal(1), Decimal("99.80")),) for symbol in symbols.values()},
        symbols=symbols,
        pacer=RequestPacer(clock=clock.monotonic, wall_clock=clock.time, sleep=clock.sleep),
        clock=clock,
        per_minute_limit=200,
    )
    return venue, clock


@pytest.mark.slow
def test_a_batch_of_200_is_sent_and_settled_without_a_429(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    runtime = paper_cycle_runtime
    venue, clock = paced_venue()
    author_operator_inputs(runtime.root, symbols=venue.symbols, max_positions=PACED_BATCH)
    store_cross_section(session, score_date=DECISION_SESSION, count=10 * PACED_BATCH)

    run_slot(runtime, venue=venue, db=session, now=DECISION_NOW)
    run_slot(runtime, venue=venue, db=session, now=EXECUTION_NOW)
    venue.close_session()
    observation = run_slot(runtime, venue=venue, db=session, now=OBSERVATION_NOW)

    result = recorded_reconciliation(runtime, observation)
    posts = [call for call in venue.mutations if call["path"] == "/v2/orders"]
    assert venue.rate_limited == 0
    assert len(posts) == PACED_BATCH
    assert result["unresolved_submissions"] == []
    assert result["pending_settlement_orders"] == []
    assert len(booked_fills(runtime)) == len(venue.fills) == PACED_BATCH
    assert result["verdict"] == "RECONCILED", result["blocking_reasons"]
    assert result["positions_compared"] == PACED_BATCH
    assert result["journal_comparison"] == "RECONCILED"
    assert clock.now > 60.0, "the batch was paced across more than one minute"


#: 09:59 New York on the execution session: one minute before its window closes.
LAST_MINUTE = "2026-11-02T14:59:00+00:00"


def one_a_minute(clock: PacingClock) -> Any:
    """A pacer allowing one request a minute, on `clock`."""
    from stock_screener.execution.external import RequestPacer

    return RequestPacer(
        requests_per_minute=1, clock=clock.monotonic, wall_clock=clock.time, sleep=clock.sleep
    )


def test_a_batch_the_window_cannot_send_is_refused_before_any_order(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    # Three orders, one request a minute, one minute left: room for one order.
    from stock_screener.paper_runtime import Code, RuntimeBindingError, StrategyDecisionStore

    runtime = paper_cycle_runtime
    venue = CycleVenue(pacer=one_a_minute(PacingClock()))
    author_operator_inputs(runtime.root)
    store_cross_section(session, score_date=DECISION_SESSION)
    run_slot(runtime, venue=venue, db=session, now=DECISION_NOW)
    decision = StrategyDecisionStore(runtime.root).require("2026-10-30").decision
    _store, before = ledger_of(runtime)

    composition = compose_slot(runtime, venue=venue, db=session, now=LAST_MINUTE)
    try:
        with pytest.raises(RuntimeBindingError, match="room for fewer") as refusal:
            composition.submit(
                decision=decision,
                gate=_PermitAll(),
                account=runtime.account,
                run_id="a-late-execution",
                now=LAST_MINUTE,
                binding=runtime.binding,
                mode=OperationsMode.EXTERNAL_PAPER,
            )
    finally:
        composition.close()

    _store, after = ledger_of(runtime)
    assert refusal.value.code == Code.BATCH_EXCEEDS_EXECUTION_WINDOW
    assert venue.mutations == []
    assert after.head_hash == before.head_hash


def test_the_same_batch_at_the_start_of_the_window_is_sent(
    paper_cycle_runtime: Any, session: Session, no_network: None
) -> None:
    # The same three orders and the same budget at 09:35: 25 minutes, room for 25.
    runtime = paper_cycle_runtime
    venue = CycleVenue(pacer=one_a_minute(PacingClock()))
    author_operator_inputs(runtime.root)
    store_cross_section(session, score_date=DECISION_SESSION)
    run_slot(runtime, venue=venue, db=session, now=DECISION_NOW)

    run_slot(runtime, venue=venue, db=session, now=EXECUTION_NOW)

    assert len([call for call in venue.mutations if call["path"] == "/v2/orders"]) == 3
