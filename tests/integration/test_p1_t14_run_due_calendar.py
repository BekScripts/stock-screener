"""P1-T14 — `run-due` finds its slots on the operational calendar.

`paper-ops run-due` built its schedule over stored benchmark bars up to today.
With bars through yesterday, today was not a session and no slot opened; the
2027-01-04 execution could not open before its own bar existed; and with
today's bar stored mid-month, today was the last session of its month, so 16:00
opened a decision two weeks early.

These tests drive the real `paper-ops run-due` and `runtime-status` commands
through Typer's runner, against a temporary operations root and a temporary
database holding only the benchmark bars each test names. The calendar and the
schedule are the commands' own; nothing substitutes them. The seams replaced
are the settings, the clock, the score reader and the composition's HTTP client,
so nothing reads `.env`, a real root, a research database or a network.
"""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import SecretStr

from data_access import (
    BenchmarkPriceRepository,
    build_session_factory,
    create_all,
    create_engine_from_url,
)
from domain import PriceBar
from stock_screener.paper_runtime import (
    RuntimeBindingError,
    write_risk_policy,
    write_symbol_mapping,
)
from stock_screener.paper_runtime.operational_calendar import operational_calendar

if TYPE_CHECKING:
    from types import ModuleType

pytestmark = pytest.mark.integration

PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
BENCHMARK = "SPY"
SYMBOLS: dict[int, str] = {1: "AAA", 2: "BBB", 3: "CCC"}
NEW_YORK = ZoneInfo("America/New_York")
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "alphatrader_tick.py"


def _load_tick() -> ModuleType:
    if "alphatrader_tick" in sys.modules:
        return sys.modules["alphatrader_tick"]
    spec = importlib.util.spec_from_file_location("alphatrader_tick", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["alphatrader_tick"] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import alphatrader_tick as tick
else:
    tick = _load_tick()


# --------------------------------------------------------------------------- #
# harness
# --------------------------------------------------------------------------- #


@dataclass
class FakeSettings:
    """Typed settings, as the CLI reads them. No environment is touched."""

    database_url: str
    benchmark_symbol: str = BENCHMARK
    alpaca_paper_base_url: str = PAPER
    alpaca_paper_account_id: str = ACCOUNT_ID
    alpaca_paper_key_id: Any = None
    alpaca_paper_secret_key: Any = None

    def __post_init__(self) -> None:
        """Attach masked test credentials."""
        self.alpaca_paper_key_id = SecretStr("PKTESTKEY01")
        self.alpaca_paper_secret_key = SecretStr("not-a-real-secret")


@dataclass
class ScriptedVenue:
    """A scripted Alpaca PAPER endpoint for a clean, empty account."""

    calls: list[str] = field(default_factory=list)

    def client(self) -> httpx.Client:
        """An HTTP client whose network is this script."""
        return httpx.Client(
            base_url=PAPER, transport=httpx.MockTransport(self._handle), timeout=5.0
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        """Answer one read; a clean account holds nothing."""
        self.calls.append(f"{request.method} {request.url.path}")
        if request.url.path == "/v2/account":
            return httpx.Response(
                200,
                json={
                    "id": ACCOUNT_ID,
                    "status": "ACTIVE",
                    "cash": "100000.00",
                    "buying_power": "100000.00",
                    "trading_blocked": False,
                    "account_blocked": False,
                },
            )
        if request.url.path in {"/v2/positions", "/v2/orders"}:
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={})


class StoppedBeforeComposingError(RuntimeBindingError):
    """Raised by a composition that only records which slot it was asked for."""

    def __init__(self) -> None:
        """Name the stop so it cannot be mistaken for a real refusal."""
        super().__init__("TEST_STOP", "the test stops here, after the slot was chosen")


def cross_section(session: str, count: int = 21) -> Any:
    """A research cross-section for one decision session."""
    from stock_screener.portfolio_risk import SecurityIdentity
    from stock_screener.strategies import StrategyInputBundle, StrategyInputRecord

    return StrategyInputBundle(
        as_of=session,
        score_version="COMPOUNDER_V1_2",
        universe_fingerprint="universe-1",
        records=tuple(
            StrategyInputRecord(
                identity=SecurityIdentity(kind="COMPANY", identity_id=index),
                final_score=90.0 - index,
                scoring_status="SCORED",
                freshness="CURRENT",
                score_date=session,
                score_version="COMPOUNDER_V1_2",
                calculated_at=f"{session}T07:40:00+00:00",
                source_fingerprint=f"fp-{index}",
            )
            for index in range(1, count + 1)
        ),
    )


@dataclass
class CliRun:
    """What one command invocation printed, and which slots it composed."""

    exit_code: int
    output: str
    exception: BaseException | None
    composed: list[Any]

    @property
    def composed_slots(self) -> list[tuple[str, str, str]]:
        """(purpose, session, decision session) of every slot composed."""
        return [(str(slot.purpose), slot.session, slot.decision_session) for slot in self.composed]


@dataclass
class Harness:
    """A bootstrapped runtime root, a bars database, and the commands over them."""

    runtime: Any
    monkeypatch: pytest.MonkeyPatch
    tmp_path: Path
    database_url: str
    venue: ScriptedVenue = field(default_factory=ScriptedVenue)
    real_compose: Any = None

    def __post_init__(self) -> None:
        """Hold the production composition before any invocation replaces it."""
        from stock_screener.paper_runtime import composition

        self.real_compose = composition.compose_operations

    def store_bars(self, *, through: str) -> None:
        """Store a benchmark bar for every weekday from 2026-09-01 to `through`."""
        engine = create_engine_from_url(self.database_url)
        try:
            factory = build_session_factory(engine)
            with factory() as db:
                day = date(2026, 9, 1)
                bars: list[PriceBar] = []
                while day <= date.fromisoformat(through):
                    if day.weekday() < 5:
                        bars.append(
                            PriceBar(
                                date=day,
                                open=500.0,
                                high=501.0,
                                low=499.0,
                                close=500.0,
                                volume=1_000_000,
                            )
                        )
                    day += timedelta(days=1)
                BenchmarkPriceRepository(db).upsert_bars(BENCHMARK, bars)
                db.commit()
        finally:
            engine.dispose()

    def run_due(self, now: str, *, mode: str = "OBSERVE_ONLY", compose: bool = True) -> CliRun:
        """Invoke the real `paper-ops run-due` at an instant.

        Args:
            now: The instant, ISO-8601 with an offset.
            mode: The operations mode.
            compose: Compose and run the slot for real. False records the slot
                the command chose and stops before composing it.
        """
        return self._invoke(["paper-ops", "run-due", "--mode", mode], now, compose=compose)

    def runtime_status(self, now: str) -> CliRun:
        """Invoke the real `paper-ops runtime-status` at an instant."""
        return self._invoke(["paper-ops", "runtime-status"], now, compose=False)

    def _invoke(self, argv: list[str], now: str, *, compose: bool) -> CliRun:
        from typer.testing import CliRunner

        import stock_screener.cli as cli
        import stock_screener.paper_operations as operations
        from stock_screener.cli import app
        from stock_screener.paper_runtime import composition

        real_compose = self.real_compose
        composed: list[Any] = []

        def compose_offline(**kwargs: Any) -> Any:
            composed.append(kwargs["slot"])
            if not compose:
                raise StoppedBeforeComposingError
            return real_compose(
                **kwargs,
                client=self.venue.client(),
                marks={f"COMPANY:{key}": Decimal("100.00") for key in SYMBOLS},
            )

        settings = FakeSettings(database_url=self.database_url)
        self.runtime.clock.set(now)
        self.monkeypatch.setattr(cli, "_bootstrap", lambda: settings)
        self.monkeypatch.setattr(cli, "_runtime_bundle_reader", lambda _settings: cross_section)
        self.monkeypatch.setattr(cli, "_git_commit", lambda: "3e254a2")
        self.monkeypatch.setattr(operations, "SystemClock", lambda: self.runtime.clock)
        self.monkeypatch.setattr(composition, "compose_operations", compose_offline)
        self.monkeypatch.chdir(self.tmp_path)  # the root is tmp_path / ".operations"

        result = CliRunner().invoke(app, argv)
        return CliRun(
            exit_code=result.exit_code,
            output=result.output,
            exception=result.exception,
            composed=composed,
        )


@pytest.fixture
def harness(paper_runtime: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Harness:
    """A bootstrapped root with operator inputs and an empty bars database."""
    write_risk_policy(
        paper_runtime.root,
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
        paper_runtime.root,
        [
            {"kind": "COMPANY", "identity_id": key, "symbol": value, "fractionable": True}
            for key, value in SYMBOLS.items()
        ],
    )
    url = f"sqlite:///{tmp_path / 'bars.db'}"
    engine = create_engine_from_url(url)
    create_all(engine)
    engine.dispose()
    return Harness(
        runtime=paper_runtime, monkeypatch=monkeypatch, tmp_path=tmp_path, database_url=url
    )


def ny(stamp: str) -> str:
    """A New York wall-clock time as an ISO-8601 instant with its offset."""
    return datetime.fromisoformat(stamp).replace(tzinfo=NEW_YORK).isoformat()


def decisions(root: Path) -> list[dict[str, Any]]:
    """Every decision record the runtime has written."""
    from stock_screener.paper_runtime import StrategyDecisionStore

    return [record.decision.as_json() for record in StrategyDecisionStore(root).all()]


# --------------------------------------------------------------------------- #
# AC1 — bars through yesterday: every slot still opens
# --------------------------------------------------------------------------- #


def test_bars_through_yesterday_the_noon_observation_runs(harness: Harness) -> None:
    harness.store_bars(through="2026-11-11")

    run = harness.run_due(ny("2026-11-12T12:00:30"))

    assert (run.exit_code, run.composed_slots) == (0, [("SESSION_OBSERVATION", "2026-11-12", "")])
    assert "slot        : SESSION_OBSERVATION for 2026-11-12" in run.output


def test_bars_through_yesterday_the_month_end_decision_runs(harness: Harness) -> None:
    harness.store_bars(through="2026-12-30")

    run = harness.run_due(ny("2026-12-31T16:00:30"))

    assert (run.exit_code, run.composed_slots) == (0, [("STRATEGY_DECISION", "2026-12-31", "")])
    assert "slot        : STRATEGY_DECISION for 2026-12-31" in run.output
    assert "strategy    : DECISION" in run.output


def test_the_year_end_decision_is_executable_on_the_first_session_of_2027(
    harness: Harness,
) -> None:
    harness.store_bars(through="2026-12-30")

    harness.run_due(ny("2026-12-31T16:00:30"))

    [decision] = decisions(harness.runtime.root)
    assert (decision["decision_session"], decision["first_execution_session"]) == (
        "2026-12-31",
        "2027-01-04",
    )


def test_bars_through_yesterday_the_execution_opens_across_the_year_end(
    harness: Harness,
) -> None:
    harness.store_bars(through="2026-12-30")
    harness.run_due(ny("2026-12-31T16:00:30"))
    harness.store_bars(through="2026-12-31")

    run = harness.run_due(ny("2027-01-04T09:35:30"))

    assert run.composed_slots == [("STRATEGY_EXECUTION", "2027-01-04", "2026-12-31")]


def test_the_execution_reaches_the_planner_for_the_year_end_decision(harness: Harness) -> None:
    """In OBSERVE_ONLY the planner's execution branch refuses by design.

    The refusal is the evidence that the execution slot ran rather than being
    skipped: `OPERATIONS_MODE_FORBIDS_MUTATION` is raised only by the planner
    once it is executing a slot. Submission itself is P1-T8's cycle test.
    """
    harness.store_bars(through="2026-12-30")
    harness.run_due(ny("2026-12-31T16:00:30"))
    harness.store_bars(through="2026-12-31")

    run = harness.run_due(ny("2027-01-04T09:35:30"))

    assert run.exit_code == 1
    assert run.output.splitlines()[-1].startswith("BLOCKED: OPERATIONS_MODE_FORBIDS_MUTATION")


def test_an_ordinary_session_after_the_execution_observes_at_noon(harness: Harness) -> None:
    harness.store_bars(through="2027-01-01")

    run = harness.run_due(ny("2027-01-04T12:00:30"))

    assert run.composed_slots == [("SESSION_OBSERVATION", "2027-01-04", "")]


@pytest.mark.parametrize("stored", [None, "2026-12-30", "2027-01-15"])
def test_the_slot_does_not_depend_on_which_bars_are_stored(
    harness: Harness, stored: str | None
) -> None:
    if stored is not None:
        harness.store_bars(through=stored)

    run = harness.run_due(ny("2026-12-31T16:00:30"), compose=False)

    assert run.composed_slots == [("STRATEGY_DECISION", "2026-12-31", "")]


# --------------------------------------------------------------------------- #
# AC2 — today's bar stored mid-month: no decision
# --------------------------------------------------------------------------- #


def test_with_todays_bar_stored_mid_month_the_close_opens_no_decision(harness: Harness) -> None:
    harness.store_bars(through="2026-11-13")

    run = harness.run_due(ny("2026-11-13T16:00:30"))

    assert (run.exit_code, run.composed_slots) == (0, [])
    assert "the SESSION_OBSERVATION slot for 2026-11-13 closed" in run.output
    assert decisions(harness.runtime.root) == []


# --------------------------------------------------------------------------- #
# AC3 — the tick and run-due agree on every instant the tick's tests cover
# --------------------------------------------------------------------------- #

#: Every instant `tests/unit/test_alphatrader_tick_plan.py` plans for, as
#: ISO-8601 with an offset.
TICK_INSTANTS: tuple[str, ...] = (
    ny("2026-12-15T12:00:20"),
    ny("2026-12-15T12:00:00"),
    ny("2026-12-15T09:35:00"),
    ny("2026-12-31T16:00:05"),
    ny("2026-12-31T12:00:00"),
    ny("2027-01-04T09:35:01"),
    ny("2027-01-04T12:00:00"),
    ny("2026-12-19T09:35:00"),
    ny("2026-12-19T12:00:00"),
    ny("2026-12-19T16:00:00"),
    ny("2026-12-25T09:35:00"),
    ny("2026-12-25T12:00:00"),
    ny("2026-12-25T16:00:00"),
    ny("2026-12-15T11:59:59"),
    ny("2026-12-15T14:00:00"),
    ny("2026-12-15T16:00:00"),
    ny("2026-12-31T16:30:00"),
    ny("2027-01-04T10:00:00"),
    "2026-10-29T16:00:00+00:00",
    "2026-11-02T16:00:00+00:00",
    "2026-11-02T17:00:00+00:00",
    "2027-03-12T16:00:00+00:00",
    "2027-03-12T17:00:00+00:00",
    "2027-03-15T16:00:00+00:00",
    "2027-03-15T18:00:00+00:00",
    "2026-10-30T20:00:05+00:00",
    ny("2028-04-03T12:00:00"),
)


def tick_verdict(now: str) -> tuple[str, str, str]:
    """What the P1-T6 tick plans at an instant: (outcome, purpose, session)."""
    plan = tick.plan_tick(
        datetime.fromisoformat(now), operational_calendar(), tick.OperatorConfig()
    )
    if plan.refusal:
        return ("REFUSED " + plan.refusal.split(":")[0], "", "")
    if not plan.commands:
        return ("NOTHING_DUE", "", "")
    return ("SLOT", plan.purpose, plan.session)


def run_due_verdict(run: CliRun) -> tuple[str, str, str]:
    """What `run-due` did at an instant: (outcome, purpose, session)."""
    if run.composed:
        [slot] = run.composed
        return ("SLOT", str(slot.purpose), slot.session)
    refusals = [line for line in run.output.splitlines() if line.startswith("STOPPED: ")]
    if refusals:
        return ("REFUSED " + refusals[0].removeprefix("STOPPED: ").split(":")[0], "", "")
    assert run.exit_code == 0, run.output
    return ("NOTHING_DUE", "", "")


@pytest.mark.parametrize("now", TICK_INSTANTS)
def test_run_due_and_the_tick_agree_on_the_slot(harness: Harness, now: str) -> None:
    run = harness.run_due(now, compose=False)

    assert run_due_verdict(run) == tick_verdict(now)


def test_the_parity_instants_cover_every_outcome() -> None:
    outcomes = {tick_verdict(now)[0] for now in TICK_INSTANTS}
    purposes = {tick_verdict(now)[1] for now in TICK_INSTANTS}

    assert outcomes == {"SLOT", "NOTHING_DUE", "REFUSED CALENDAR_EXHAUSTED"}
    assert purposes == {"", "SESSION_OBSERVATION", "STRATEGY_DECISION", "STRATEGY_EXECUTION"}


# --------------------------------------------------------------------------- #
# AC4 — past the calendar: refused by name
# --------------------------------------------------------------------------- #


def test_an_instant_after_the_last_declared_session_is_refused_by_name(
    harness: Harness,
) -> None:
    run = harness.run_due(ny("2028-04-03T12:00:30"))

    assert (run.exit_code, run.composed) == (1, [])
    assert run.output.splitlines()[-1].startswith("STOPPED: CALENDAR_EXHAUSTED: ")


def test_the_last_declared_session_is_not_refused(harness: Harness) -> None:
    run = harness.run_due(ny("2028-03-31T16:00:30"), compose=False)

    assert run.composed_slots == [("STRATEGY_DECISION", "2028-03-31", "")]


# --------------------------------------------------------------------------- #
# AC5 — runtime-status reports the slots run-due will find
# --------------------------------------------------------------------------- #


def test_runtime_status_lists_the_year_end_slots_with_no_bars_stored(harness: Harness) -> None:
    run = harness.runtime_status(ny("2026-12-31T15:00:00"))

    lines = run.output.splitlines()
    start = lines.index("  NEXT SLOTS")
    assert lines[start + 2 : start + 6] == [
        "    2026-12-31T16:00:00-05:00  STRATEGY_DECISION",
        "    2027-01-04T09:35:00-05:00  STRATEGY_EXECUTION (executes the 2026-12-31 decision)",
        "    2027-01-04T12:00:00-05:00  SESSION_OBSERVATION",
        "    2027-01-05T12:00:00-05:00  SESSION_OBSERVATION",
    ]


def test_runtime_status_names_the_operational_calendar(harness: Harness) -> None:
    run = harness.runtime_status(ny("2026-12-31T15:00:00"))

    assert (
        "    calendar                  : US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2028Q1_V1, "
        "last session 2028-03-31"
    ) in run.output.splitlines()


def test_runtime_status_agrees_with_the_slot_run_due_opens(harness: Harness) -> None:
    status = harness.runtime_status(ny("2026-12-31T15:00:00"))
    first = next(line for line in status.output.splitlines() if line.startswith("    2026-"))
    due_at = first.split()[0]

    run = harness.run_due(due_at, compose=False)

    assert run.composed_slots == [("STRATEGY_DECISION", "2026-12-31", "")]


def test_runtime_status_past_the_calendar_says_it_is_exhausted(harness: Harness) -> None:
    run = harness.runtime_status(ny("2028-04-03T12:00:00"))

    assert run.exit_code == 0
    assert any(line.startswith("    CALENDAR_EXHAUSTED: ") for line in run.output.splitlines())


# --------------------------------------------------------------------------- #
# the run ids are stable while bars are added
# --------------------------------------------------------------------------- #


def test_a_slots_run_id_does_not_move_when_a_bar_is_stored(harness: Harness) -> None:
    """Over bars, the schedule's fingerprint moved with every stored bar.

    A run id digests the schedule fingerprint, so a decision retried after
    `run-daily` stored the day's bar got a different run id from the first
    attempt and was not recognised as the same run.
    """
    from stock_screener.paper_operations import OperationsMode

    harness.store_bars(through="2026-12-30")
    first = harness.run_due(ny("2026-12-31T16:00:30"), compose=False)
    harness.store_bars(through="2026-12-31")
    second = harness.run_due(ny("2026-12-31T16:00:30"), compose=False)

    ids = {
        slot.run_id(account_binding_fingerprint="acct", mode=OperationsMode.OBSERVE_ONLY)
        for slot in (*first.composed, *second.composed)
    }
    assert len(ids) == 1


def test_run_due_reads_no_benchmark_bar(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    import stock_screener.backtest.backfill as backfill

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("run-due read the benchmark calendar")

    monkeypatch.setattr(backfill, "market_sessions", refuse)

    run = harness.run_due(ny("2026-12-15T12:00:30"), compose=False)

    assert run.composed_slots == [("SESSION_OBSERVATION", "2026-12-15", "")]


def test_the_decision_records_the_operational_calendar(harness: Harness) -> None:
    harness.run_due(ny("2026-12-31T16:00:30"))

    [decision] = decisions(harness.runtime.root)
    assert decision["calendar_fingerprint"] == operational_calendar().fingerprint()


# --------------------------------------------------------------------------- #
# P1-T17 — across the first calendar version's end
# --------------------------------------------------------------------------- #

#: Every slot, and an instant between slots, on every day from 2027-03-29 to
#: 2027-04-05. The first calendar version ended on 2027-03-31, so this range
#: crosses where `run-due` and the tick used to stop.
CROSSING_INSTANTS = tuple(
    ny(f"{day}T{clock}")
    for day in (
        "2027-03-29",
        "2027-03-30",
        "2027-03-31",
        "2027-04-01",
        "2027-04-02",
        "2027-04-03",
        "2027-04-04",
        "2027-04-05",
    )
    for clock in ("09:35:30", "12:00:30", "16:00:30", "20:00:00")
)


@pytest.mark.parametrize("now", CROSSING_INSTANTS)
def test_run_due_and_the_tick_agree_across_the_old_calendar_end(harness: Harness, now: str) -> None:
    run = harness.run_due(now, compose=False)

    assert run_due_verdict(run) == tick_verdict(now)


def test_no_instant_across_the_old_calendar_end_is_refused() -> None:
    outcomes = {tick_verdict(now)[0] for now in CROSSING_INSTANTS}

    assert outcomes == {"SLOT", "NOTHING_DUE"}


def test_the_march_2027_decision_opens_at_the_close_and_executes_on_2027_04_01() -> None:
    assert tick_verdict(ny("2027-03-31T16:00:30")) == ("SLOT", "STRATEGY_DECISION", "2027-03-31")
    assert tick_verdict(ny("2027-04-01T09:35:30")) == (
        "SLOT",
        "STRATEGY_EXECUTION",
        "2027-04-01",
    )


def test_the_march_2027_decision_is_recorded_with_its_execution_session(
    harness: Harness,
) -> None:
    run = harness.run_due(ny("2027-03-31T16:00:30"))

    [decision] = decisions(harness.runtime.root)
    assert (run.exit_code, run.composed_slots) == (0, [("STRATEGY_DECISION", "2027-03-31", "")])
    assert (decision["decision_session"], decision["first_execution_session"]) == (
        "2027-03-31",
        "2027-04-01",
    )


def test_the_march_2027_decision_opens_its_execution_slot_on_2027_04_01(
    harness: Harness,
) -> None:
    harness.run_due(ny("2027-03-31T16:00:30"))

    run = harness.run_due(ny("2027-04-01T09:35:30"), compose=False)

    assert run.composed_slots == [("STRATEGY_EXECUTION", "2027-04-01", "2027-03-31")]


def test_the_2027_year_end_decision_is_executable_on_2028_01_03(harness: Harness) -> None:
    harness.run_due(ny("2027-12-31T16:00:30"))

    [decision] = decisions(harness.runtime.root)
    assert (decision["decision_session"], decision["first_execution_session"]) == (
        "2027-12-31",
        "2028-01-03",
    )


def test_a_decision_rerun_after_the_calendar_changes_recovers_the_stored_decision(
    harness: Harness,
) -> None:
    """A slot's run id digests the calendar, so a deploy moves it.

    A decision slot run under the first version and retried under the second is
    not recognised as the same run. What stops a second decision is the stored
    one: the session is already decided, so the retry recovers that decision,
    taken under the calendar it was taken under, rather than deciding again.
    """
    import stock_screener.paper_runtime.operational_calendar as calendars
    from stock_screener.paper_operations import OperationsMode

    first_version = calendars.operational_calendar(declaration=calendars.CALENDAR_2026Q4_2027Q1_V1)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(calendars, "operational_calendar", lambda: first_version)
        first = harness.run_due(ny("2027-02-26T16:00:30"))
    [taken] = decisions(harness.runtime.root)

    retry = harness.run_due(ny("2027-02-26T16:00:45"))

    ids = {
        slot.run_id(account_binding_fingerprint="acct", mode=OperationsMode.OBSERVE_ONLY)
        for slot in (*first.composed, *retry.composed)
    }
    assert len(ids) == 2
    assert taken["calendar_fingerprint"] == first_version.fingerprint()
    assert retry.exit_code == 0
    assert "already decided" in retry.output
    assert "recovers it rather than deciding again" in retry.output
    assert decisions(harness.runtime.root) == [taken]
