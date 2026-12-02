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
from datetime import UTC, date, datetime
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

#: How the venue fills each symbol: `(share of the order, price)` per execution.
#: AAA fills at once; BBB fills in two executions at different prices; CCC
#: fills half and the rest expires at the close. Every price is below the
#: sizing mark, so the book can always fund what the venue reports.
FILL_SCRIPT: dict[str, tuple[tuple[Decimal, Decimal], ...]] = {
    "AAA": ((Decimal(1), Decimal("99.80")),),
    "BBB": ((Decimal("0.4"), Decimal("99.50")), (Decimal("0.6"), Decimal("99.70"))),
    "CCC": ((Decimal("0.5"), Decimal("99.60")),),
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

    orders: list[dict[str, Any]] = field(default_factory=list)
    fills: list[dict[str, Any]] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)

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

    def held(self) -> dict[str, Decimal]:
        """The quantity the venue holds per symbol, from its own executions."""
        totals: dict[str, Decimal] = {}
        for row in self.fills:
            totals[row["symbol"]] = totals.get(row["symbol"], Decimal(0)) + Decimal(row["qty"])
        return totals

    def spent(self) -> Decimal:
        """What the executions cost, exactly."""
        return sum((Decimal(row["qty"]) * Decimal(row["price"]) for row in self.fills), Decimal(0))

    def cash(self) -> Decimal:
        """Opening cash less what the executions cost, in cents as the venue reports it."""
        return (OPENING_CASH - self.spent()).quantize(Decimal("0.01"))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        """Answer one request, or refuse a host that is not the paper venue."""
        if request.url.host != PAPER_HOST:
            raise AssertionError(f"the cycle reached a host other than the venue: {request.url}")
        path = request.url.path
        method = request.method
        body = json.loads(request.content) if request.content else {}
        self.calls.append({"method": method, "path": path, "json": body})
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
            wanted = request.url.params.get("client_order_id")
            for row in self.orders:
                if row["client_order_id"] == wanted:
                    return httpx.Response(200, json=row)
            return httpx.Response(404, json={"message": "order not found"})
        if path == "/v2/orders":
            status = request.url.params.get("status", "all")
            working = {"accepted", "new", "partially_filled"}
            return httpx.Response(
                200,
                json=[row for row in self.orders if status != "open" or row["status"] in working],
            )
        return httpx.Response(200, json={})

    def _accept(self, body: dict[str, Any]) -> dict[str, Any]:
        """Accept one order and execute it as the fill script says."""
        remote_id = f"remote-{len(self.orders) + 1}"
        symbol = str(body["symbol"])
        quantity = Decimal(str(body["qty"]))
        filled = Decimal(0)
        cumulative = Decimal(0)
        for index, (share, price) in enumerate(FILL_SCRIPT[symbol], start=1):
            # Each execution brings the order to its cumulative share, so a
            # script whose shares sum to one fills the order exactly.
            cumulative += share
            target = (
                quantity if cumulative == 1 else (quantity * cumulative).quantize(STEP, ROUND_DOWN)
            )
            part = target - filled
            filled = target
            self.fills.append(
                {
                    "id": f"exec-{remote_id}-{index}",
                    "activity_type": "FILL",
                    "type": "fill" if filled == quantity else "partial_fill",
                    "order_id": remote_id,
                    "symbol": symbol,
                    "side": str(body["side"]),
                    "qty": str(part),
                    "price": str(price),
                    # One clock across the account: every execution is later
                    # than the one before it, whichever order it belongs to.
                    "transaction_time": f"2026-11-02T14:35:{10 + len(self.fills):02d}Z",
                }
            )
        order = {
            "id": remote_id,
            "client_order_id": str(body["client_order_id"]),
            "symbol": symbol,
            "side": str(body["side"]),
            "qty": str(quantity),
            "filled_qty": str(filled),
            "status": "filled" if filled == quantity else "partially_filled",
            "type": "market",
            "time_in_force": "day",
        }
        self.orders.append(order)
        # The venue answers the POST before anything trades.
        return {**order, "filled_qty": "0", "status": "accepted"}


def author_operator_inputs(root: Path) -> None:
    """Author the risk policy and symbol mapping a runtime needs to compose.

    Test limits, deliberately wide so risk does not constrain what the cycle
    test is about. Nothing authorises them for anything, and
    `production_authorized` stays False.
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
    runtime.clock.set(now)
    slot = runtime.schedule.slot_for(now)
    assert slot is not None, f"no slot is open at {now}"
    composition = compose_operations(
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
    )
    try:
        outcome = composition.coordinator.run_due(
            mode=OperationsMode.EXTERNAL_PAPER, plan_and_submit=composition.planner
        )
    finally:
        composition.close()
    return SlotRun(outcome=outcome, composition=composition)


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
