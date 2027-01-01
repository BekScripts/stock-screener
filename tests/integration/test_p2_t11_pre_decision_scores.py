"""P2-T11 — the decision session is scored before the open, on completed bars.

The month-end decision admits only scores computed by 16:00 New York, and the
schedule used to compute them after it. These tests run the order the schedule
now runs things in: the tick at 08:30 runs the real `run-daily`, the tick at
16:00 runs the real `paper-ops run-due`, and the decision reads the rows through
the command's own reader.

Scoring before the open adds one hazard of its own: a vendor may already hold a
partial bar dated the decision session. `--bars-before-score-date` keeps such a
bar out of the request, out of storage and out of every metric, and the tests
for it use a vendor that returns bars nobody asked for.

Everything is synthetic: made-up companies, a frozen clock, a temporary
database and operations root, a fake vendor and a scripted venue. Nothing here
reads `.env`, a real root or a network.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import SecretStr
from typer.testing import CliRunner

from api_clients import ProviderAuthError, ProviderDataError
from data_access import (
    BenchmarkPriceRepository,
    CompanyRepository,
    FinancialSnapshotRepository,
    PriceHistoryRepository,
    build_session_factory,
    create_all,
    create_engine_from_url,
    session_scope,
)
from domain import CompanyProfile, FinancialPeriod, PriceBar
from stock_screener.config import Settings
from stock_screener.execution import fingerprint_of
from stock_screener.paper_runtime import (
    StrategyDecisionStore,
    write_risk_policy,
    write_symbol_mapping,
)
from stock_screener.paper_runtime.profiles import score_availability_profile
from stock_screener.portfolio_risk import SecurityIdentity
from stock_screener.scanning import update_benchmark, update_market_data
from stock_screener.scoring import enrich_candidates, score_market
from stock_screener.strategies import StrategyError, StrategyInputBundle, StrategyInputRecord

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence
    from types import ModuleType

    from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "alphatrader_tick.py"
NEW_YORK = ZoneInfo("America/New_York")
PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"

#: The last session of January 2027, and the session before it.
DECISION = date(2027, 1, 29)
PREVIOUS = date(2027, 1, 28)
SYMBOLS: dict[int, str] = {1: "SYNA", 2: "SYNB", 3: "SYNC"}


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
# Synthetic data
# --------------------------------------------------------------------------- #


def bar(day: date, price: float) -> PriceBar:
    """One flat daily bar."""
    return PriceBar(
        date=day, open=price, high=price * 1.001, low=price * 0.999, close=price, volume=1_000_000.0
    )


def history(annual_return: float, *, end_price: float = 40.0) -> list[PriceBar]:
    """Four hundred daily bars ending on the session before the decision."""
    daily = (1 + annual_return) ** (1 / 365)
    return [
        bar(PREVIOUS - timedelta(days=offset), end_price / daily**offset)
        for offset in reversed(range(400))
    ]


def quarters(growth: float) -> list[FinancialPeriod]:
    """Sixteen healthy quarters, the newest ending 2026-12-31."""
    periods = []
    for index in range(16):
        revenue = 100_000_000.0 * (1 + growth) ** (index / 4)
        periods.append(
            FinancialPeriod(
                period_end=date(2026, 12, 31) - timedelta(days=91 * (15 - index)),
                revenue=revenue,
                gross_profit=revenue * 0.62,
                operating_income=revenue * 0.10,
                free_cash_flow=revenue * 0.15,
                cash=400_000_000.0,
                total_debt=50_000_000.0,
                shares_outstanding=100_000_000.0 * 1.01 ** (index / 4),
                source="synthetic",
            )
        )
    return periods


GROWTH = {"SYNA": 0.45, "SYNB": 0.20, "SYNC": 0.03}
COMPLETED: dict[str, list[PriceBar]] = {
    "SYNA": history(0.45),
    "SYNB": history(0.20),
    "SYNC": history(0.02),
    "SPY": history(0.10, end_price=500.0),
}
#: What a vendor might already hold at 08:30: far enough from the last close
#: that any metric reading one moves.
PARTIAL = {"SYNA": 8.0, "SYNB": 90.0, "SYNC": 120.0, "SPY": 900.0}


def profile(ticker: str) -> CompanyProfile:
    """One synthetic company."""
    return CompanyProfile(
        ticker=ticker,
        name=f"Synthetic {ticker}",
        exchange="NASDAQ",
        sector="Technology",
        industry="Software - Application",
        market_cap=1_200_000_000.0,
        average_volume=1_000_000.0,
    )


@dataclass
class Vendor:
    """A market-data vendor that ignores the requested end date.

    It returns every bar it holds from `start` on, so a test proves the bars
    were dropped here rather than politely withheld by the vendor.
    """

    extra_days: tuple[date, ...] = ()
    batch_fails: bool = False
    rejects_credentials: bool = False
    requests: list[tuple[date, date]] = field(default_factory=list)

    def get_stock_universe(self) -> list[CompanyProfile]:
        """The three synthetic companies."""
        if self.rejects_credentials:
            raise ProviderAuthError("synthetic rejection")
        return [profile(ticker) for ticker in SYMBOLS.values()]

    def get_daily_prices(self, ticker: str, start: date, end: date) -> list[PriceBar]:
        """Every held bar from `start` on, including ones past `end`."""
        self.requests.append((start, end))
        held = COMPLETED[ticker] + [bar(day, PARTIAL[ticker]) for day in self.extra_days]
        return [row for row in held if row.date >= start]

    def get_daily_prices_batch(
        self, tickers: Sequence[str], start: date, end: date
    ) -> dict[str, list[PriceBar]]:
        """The same, for several symbols."""
        if self.batch_fails:
            raise ProviderDataError("synthetic batch failure")
        return {ticker: self.get_daily_prices(ticker, start, end) for ticker in tickers}


@dataclass
class Profiles:
    """A metered profile source whose figures carry no date."""

    asked_for: list[str] = field(default_factory=list)

    def get_company_profile(self, ticker: str) -> CompanyProfile:
        """A profile that verifies, with a different market capitalisation."""
        self.asked_for.append(ticker)
        return profile(ticker).model_copy(update={"market_cap": 1_500_000_000.0})


@dataclass
class Store:
    """A temporary database, and what the tests read back out of it."""

    path: Path

    @property
    def url(self) -> str:
        return f"sqlite:///{self.path}"

    def newest(self, table: str) -> str:
        """The newest bar date in `price_history` or `benchmark_prices`."""
        with closing(sqlite3.connect(self.path)) as db:
            return str(db.execute(f"select max(date) from {table}").fetchone()[0])  # noqa: S608

    def snapshots(self, score_date: date = DECISION) -> list[dict[str, Any]]:
        """Every stored score column, without when it was computed."""
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "select * from score_snapshots where score_date = ? order by company_id",
                (score_date.isoformat(),),
            ).fetchall()
        return [
            {key: row[key] for key in row.keys() if key not in {"id", "calculated_at"}}  # noqa: SIM118
            for row in rows
        ]

    def calculated_at(self, score_date: date = DECISION) -> set[str]:
        """When the stored scores say they were computed, in UTC."""
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                "select calculated_at from score_snapshots where score_date = ?",
                (score_date.isoformat(),),
            ).fetchall()
        return {str(row[0]).split(".")[0] for row in rows}


def _session(store: Store) -> Iterator[Session]:
    engine = create_engine_from_url(store.url)
    try:
        with session_scope(build_session_factory(engine)) as db:
            yield db
    finally:
        engine.dispose()


def new_store(path: Path) -> Store:
    """A database holding the companies and the night's fundamentals, no bars."""
    store = Store(path)
    engine = create_engine_from_url(store.url)
    create_all(engine)
    engine.dispose()
    for db in _session(store):
        for company_id, ticker in SYMBOLS.items():
            CompanyRepository(db).upsert_profile(profile(ticker))
            FinancialSnapshotRepository(db).upsert_periods(company_id, quarters(GROWTH[ticker]))
    return store


def store_bars(
    store: Store, *, company_partial: bool = False, benchmark_partial: bool = False
) -> None:
    """Store the completed bars, and a decision-session bar where asked."""
    for db in _session(store):
        for company_id, ticker in SYMBOLS.items():
            extra = [bar(DECISION, PARTIAL[ticker])] if company_partial else []
            PriceHistoryRepository(db).upsert_bars(company_id, COMPLETED[ticker] + extra)
        extra = [bar(DECISION, PARTIAL["SPY"])] if benchmark_partial else []
        BenchmarkPriceRepository(db).upsert_bars("SPY", COMPLETED["SPY"] + extra)


def settings_for(store: Store) -> Settings:
    """Typed settings over the temporary database, with made-up credentials."""
    return Settings(
        environment="test",
        database_url=store.url,
        alpaca_paper_base_url=PAPER,
        alpaca_paper_account_id=ACCOUNT_ID,
        alpaca_paper_key_id=SecretStr("PKTESTKEY01"),
        alpaca_paper_secret_key=SecretStr("not-a-real-secret"),
    )


@pytest.fixture
def store(tmp_path: Path) -> Store:
    """The database most tests use."""
    return new_store(tmp_path / "scores.db")


# --------------------------------------------------------------------------- #
# Ingestion: neither requested nor stored
# --------------------------------------------------------------------------- #

PAST_THE_BOUND = (DECISION, DECISION + timedelta(days=3))


def ingest(store: Store, vendor: Vendor, *, bars_before: date | None) -> None:
    """Run both price stages as `run-daily` does on the decision session."""
    settings = settings_for(store)
    for db in _session(store):
        update_market_data(db, vendor, settings, today=DECISION, bars_before=bars_before)
        update_benchmark(db, vendor, settings, today=DECISION, bars_before=bars_before)


@pytest.mark.parametrize("batch_fails", [False, True], ids=["batch", "one by one"])
@pytest.mark.parametrize("table", ["price_history", "benchmark_prices"])
def test_a_decision_session_or_future_bar_the_vendor_returns_is_not_stored(
    store: Store, table: str, batch_fails: bool
) -> None:
    ingest(store, Vendor(PAST_THE_BOUND, batch_fails=batch_fails), bars_before=DECISION)

    assert store.newest(table) == PREVIOUS.isoformat()


def test_the_bounded_price_stages_ask_for_nothing_past_the_previous_day(store: Store) -> None:
    vendor = Vendor()

    ingest(store, vendor, bars_before=DECISION)

    assert {end for _, end in vendor.requests} == {PREVIOUS}


@pytest.mark.parametrize("table", ["price_history", "benchmark_prices"])
def test_without_the_bound_the_price_stages_still_store_todays_bar(
    store: Store, table: str
) -> None:
    ingest(store, Vendor((DECISION,)), bars_before=None)

    assert store.newest(table) == DECISION.isoformat()


def test_without_the_bound_the_price_stages_still_ask_through_today(store: Store) -> None:
    vendor = Vendor()

    ingest(store, vendor, bars_before=None)

    assert {end for _, end in vendor.requests} == {DECISION}


def test_a_stored_bar_far_past_the_bound_does_not_turn_the_request_around(store: Store) -> None:
    ingest(store, Vendor((DECISION + timedelta(days=30),)), bars_before=None)
    vendor = Vendor()

    ingest(store, vendor, bars_before=DECISION)

    assert all(start < end for start, end in vendor.requests)


# --------------------------------------------------------------------------- #
# Scoring: a bar already stored is not read
# --------------------------------------------------------------------------- #

PARTIAL_BARS = pytest.mark.parametrize(
    ("company", "benchmark"),
    [(True, False), (False, True), (True, True)],
    ids=["company", "benchmark", "both"],
)


def scored(store: Store, *, bars_before: date | None, enrich: bool = False) -> list[dict[str, Any]]:
    """Score the decision session, optionally enrich, and read the rows back."""
    settings = settings_for(store)
    for db in _session(store):
        score_market(db, settings, score_date=DECISION, bars_before=bars_before)
        if enrich:
            report = enrich_candidates(
                db,
                Profiles(),  # type: ignore[arg-type] # only the profile lookup is ever called
                settings,
                score_date=DECISION,
                bars_before=bars_before,
            )
            assert report.rescored == len(SYMBOLS)
    return store.snapshots()


@PARTIAL_BARS
@pytest.mark.parametrize("enrich", [False, True], ids=["scored", "enriched"])
def test_under_the_bound_a_stored_partial_bar_changes_no_stored_score_column(
    tmp_path: Path, company: bool, benchmark: bool, enrich: bool
) -> None:
    clean, partial = new_store(tmp_path / "clean.db"), new_store(tmp_path / "partial.db")
    store_bars(clean)
    store_bars(partial, company_partial=company, benchmark_partial=benchmark)

    expected = scored(clean, bars_before=DECISION, enrich=enrich)

    assert [row["scoring_status"] for row in expected] == ["SCORED"] * len(SYMBOLS)
    assert scored(partial, bars_before=DECISION, enrich=enrich) == expected


@PARTIAL_BARS
@pytest.mark.parametrize("enrich", [False, True], ids=["scored", "enriched"])
def test_without_the_bound_a_stored_partial_bar_changes_the_scores(
    tmp_path: Path, company: bool, benchmark: bool, enrich: bool
) -> None:
    # The control: these bars do move the scores when nothing excludes them.
    clean, partial = new_store(tmp_path / "clean.db"), new_store(tmp_path / "partial.db")
    store_bars(clean)
    store_bars(partial, company_partial=company, benchmark_partial=benchmark)

    assert scored(partial, bars_before=None, enrich=enrich) != scored(
        clean, bars_before=None, enrich=enrich
    )


@pytest.mark.parametrize("enrich", [False, True], ids=["scored", "enriched"])
def test_with_only_completed_bars_the_bound_changes_nothing(tmp_path: Path, enrich: bool) -> None:
    bounded, unbounded = new_store(tmp_path / "bounded.db"), new_store(tmp_path / "unbounded.db")
    store_bars(bounded)
    store_bars(unbounded)

    assert scored(bounded, bars_before=DECISION, enrich=enrich) == scored(
        unbounded, bars_before=None, enrich=enrich
    )


# --------------------------------------------------------------------------- #
# The commands, on a frozen clock
# --------------------------------------------------------------------------- #


def ny(day: date, clock: str) -> datetime:
    """A New York wall-clock time on a day."""
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=NEW_YORK)


@dataclass
class ScriptedVenue:
    """A scripted Alpaca PAPER endpoint for a clean, empty account."""

    mutations: int = 0

    def client(self) -> httpx.Client:
        """An HTTP client whose network is this script."""
        return httpx.Client(
            base_url=PAPER, transport=httpx.MockTransport(self._handle), timeout=5.0
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        """Answer one read; a clean account holds nothing."""
        self.mutations += request.method != "GET"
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
        return httpx.Response(200, json=[])


@dataclass
class Machine:
    """The scheduled commands over one database and one operations root.

    `at` moves the only clock: the tick's, the pipeline's, the one that stamps
    `calculated_at` and the coordinator's are all this one.
    """

    store: Store
    runtime: Any
    tmp_path: Path
    monkeypatch: pytest.MonkeyPatch
    vendor: Vendor = field(default_factory=lambda: Vendor((DECISION,)))
    venue: ScriptedVenue = field(default_factory=ScriptedVenue)
    now: datetime = field(default_factory=lambda: ny(DECISION, "08:30:00"))
    profiles: Profiles | None = None
    alerts: list[str] = field(default_factory=list)
    ran: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        """Point every seam the commands have at this machine."""
        import stock_screener.cli as cli
        import stock_screener.paper_operations as operations
        from stock_screener.paper_runtime import composition

        machine = self

        class Clock(datetime):
            """`datetime.now` reading the machine's clock."""

            @classmethod
            def now(cls, tz: tzinfo | None = None) -> Self:
                moment = machine.now.astimezone(tz)
                return cls.fromisoformat(moment.isoformat())

        real_compose = composition.compose_operations

        def compose_offline(**kwargs: Any) -> Any:
            return real_compose(
                **kwargs,
                client=self.venue.client(),
                marks={f"COMPANY:{key}": Decimal("40.00") for key in SYMBOLS},
            )

        patch = self.monkeypatch.setattr
        for module in ("scoring.engine", "scanning.ingestion", "scanning.scanner"):
            patch(f"stock_screener.{module}.datetime", Clock)
        patch("data_access.repositories._utcnow", lambda: self.now.astimezone(UTC))
        patch(cli, "_bootstrap", lambda: settings_for(self.store))
        patch(cli, "build_market_data_provider", lambda _settings: self.vendor)
        patch(cli, "build_profile_provider", lambda _settings: self.profiles)
        patch(cli, "_git_commit", lambda: "3e254a2")
        patch(operations, "SystemClock", lambda: self.runtime.clock)
        patch(composition, "compose_operations", compose_offline)
        self.monkeypatch.chdir(self.tmp_path)  # the root is tmp_path / ".operations"

    def command(self, *argv: str) -> tuple[int, str]:
        """Run one real `stock-screener` command at the machine's instant."""
        from stock_screener.cli import app

        self.runtime.clock.set(self.now.isoformat())
        result = CliRunner().invoke(app, list(argv))
        return result.exit_code, result.output

    def run_daily_at(self, now: datetime, *options: str) -> tuple[int, str]:
        """Run `run-daily` by hand at an instant."""
        self.now = now
        return self.command("run-daily", "--skip-fundamentals", *options)

    def tick_at(self, now: datetime) -> int:
        """Fire one real tick at an instant; its commands run for real."""
        self.now = now

        def run(argv: Sequence[str], on_line: Callable[[str], None]) -> int:
            self.ran.append(" ".join(argv[4:]))
            code, output = self.command(*argv[4:])
            for line in output.splitlines():
                on_line(line)
            return code

        config = self.tmp_path / "tick.toml"
        config.write_text('alert_command = ["/opt/notify"]\n', encoding="utf-8")
        logs = self.tmp_path / "logs"
        code: int = tick.run_tick(
            tick.TickPaths(config=config, log_dir=logs, lock=logs / "tick.lock", uv="uv"),
            tick.TickEnvironment(
                clock=lambda: self.now,
                clock_synchronised=lambda: True,
                run_command=run,
                send_alert=self._alert,
                calendar=_calendar(),
                secrets=(),
            ),
        )
        return code

    def _alert(self, _argv: Sequence[str], message: str) -> str:
        self.alerts.append(message)
        return "alert sent"

    @property
    def log(self) -> str:
        """The day's tick log."""
        path = self.tmp_path / "logs" / f"tick-{self.now.date()}.log"
        return path.read_text(encoding="utf-8")

    @property
    def decision(self) -> Any:
        """The frozen decision for the session, or None."""
        return StrategyDecisionStore(self.runtime.root).read(DECISION.isoformat())


def _calendar() -> Any:
    from stock_screener.paper_runtime.operational_calendar import operational_calendar

    return operational_calendar()


@pytest.fixture
def machine(
    store: Store, paper_runtime: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Machine:
    """A bootstrapped temporary runtime with its operator inputs authored."""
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
    return Machine(store, paper_runtime, tmp_path, monkeypatch)


BOUND = "--bars-before-score-date"


def test_run_daily_with_the_option_names_the_newest_bars_it_scored(machine: Machine) -> None:
    code, output = machine.run_daily_at(ny(DECISION, "08:30:00"), BOUND)

    assert code == 0, output
    assert (
        "price bars: only those before 2027-01-29; newest company 2027-01-28, "
        "newest benchmark SPY 2027-01-28" in output
    )


def test_run_daily_with_the_option_scores_as_if_no_partial_bar_existed(
    machine: Machine, tmp_path: Path
) -> None:
    # Every stage at once: the vendor returns partial bars and earlier ones are
    # already stored.
    store_bars(machine.store, company_partial=True, benchmark_partial=True)
    clean = new_store(tmp_path / "clean.db")
    store_bars(clean)

    code, output = machine.run_daily_at(ny(DECISION, "08:30:00"), BOUND)

    assert code == 0, output
    assert machine.store.snapshots() == scored(clean, bars_before=None)


def test_run_daily_with_the_option_never_asks_a_configured_profile_vendor(
    machine: Machine, tmp_path: Path
) -> None:
    machine.profiles = Profiles()
    unenriched = new_store(tmp_path / "unenriched.db")
    store_bars(unenriched)

    code, output = machine.run_daily_at(ny(DECISION, "08:30:00"), BOUND)

    assert code == 0, output
    assert machine.profiles.asked_for == []
    assert machine.store.snapshots() == scored(unenriched, bars_before=None)


@pytest.mark.parametrize("profiles", [None, Profiles()], ids=["no vendor", "vendor configured"])
def test_run_daily_with_the_option_says_enrichment_was_skipped(
    machine: Machine, profiles: Profiles | None
) -> None:
    machine.profiles = profiles

    _, output = machine.run_daily_at(ny(DECISION, "08:30:00"), BOUND)

    assert [line for line in output.splitlines() if line.startswith("enrichment")] == [
        "enrichment: skipped (--bars-before-score-date)"
    ]


def test_run_daily_without_the_option_still_enriches(machine: Machine, tmp_path: Path) -> None:
    machine.profiles = Profiles()
    enriched = new_store(tmp_path / "enriched.db")
    store_bars(enriched, company_partial=True, benchmark_partial=True)

    code, output = machine.run_daily_at(ny(DECISION, "08:30:00"))

    assert code == 0, output
    assert "enrichment: skipped" not in output
    assert sorted(machine.profiles.asked_for) == sorted(SYMBOLS.values())
    assert machine.store.snapshots() == scored(enriched, bars_before=None, enrich=True)


def test_run_daily_without_the_option_still_stores_and_scores_todays_bar(
    machine: Machine, tmp_path: Path
) -> None:
    with_todays_bar = new_store(tmp_path / "with.db")
    store_bars(with_todays_bar, company_partial=True, benchmark_partial=True)

    code, output = machine.run_daily_at(ny(DECISION, "08:30:00"))

    assert code == 0, output
    assert "price bars:" not in output
    assert machine.store.newest("price_history") == DECISION.isoformat()
    assert machine.store.snapshots() == scored(with_todays_bar, bars_before=None)


# --------------------------------------------------------------------------- #
# The day, in the order the schedule runs it
# --------------------------------------------------------------------------- #


def test_scored_at_half_past_eight_the_session_decides_at_the_close(machine: Machine) -> None:
    scored_exit = machine.tick_at(ny(DECISION, "08:30:01"))
    decided_exit = machine.tick_at(ny(DECISION, "16:00:01"))

    assert (scored_exit, decided_exit, machine.alerts) == (0, 0, []), machine.log
    assert machine.ran == [
        "run-daily --skip-fundamentals --bars-before-score-date",
        "paper-ops run-due --mode OBSERVE_ONLY",
    ]
    assert machine.decision.decision.decision_session == "2027-01-29"
    assert machine.decision.decision.considered_count == len(SYMBOLS)
    assert machine.venue.mutations == 0


def test_the_decision_rests_on_the_previous_sessions_close_whatever_the_vendor_holds(
    machine: Machine, tmp_path: Path
) -> None:
    clean = new_store(tmp_path / "clean.db")
    store_bars(clean)

    machine.tick_at(ny(DECISION, "08:30:01"))

    assert (machine.store.newest("price_history"), machine.store.newest("benchmark_prices")) == (
        "2027-01-28",
        "2027-01-28",
    )
    assert machine.store.snapshots() == scored(clean, bars_before=None)
    assert "newest company 2027-01-28, newest benchmark SPY 2027-01-28" in machine.log


def test_the_scores_carry_the_instant_they_were_computed(machine: Machine) -> None:
    machine.tick_at(ny(DECISION, "08:30:01"))

    assert machine.store.calculated_at() == {"2027-01-29 13:30:01"}


def test_a_rescore_after_the_cutoff_refuses_the_decision_and_uses_no_older_row(
    machine: Machine,
) -> None:
    machine.run_daily_at(ny(PREVIOUS, "08:30:00"))
    machine.tick_at(ny(DECISION, "08:30:01"))
    machine.run_daily_at(ny(DECISION, "16:01:00"), BOUND)

    code = machine.tick_at(ny(DECISION, "16:02:00"))

    assert machine.store.snapshots(PREVIOUS)
    assert machine.store.calculated_at() == {"2027-01-29 21:01:00"}
    assert (code, machine.decision) == (tick.EXIT_BLOCKED, None)
    assert "BLOCKED: STRATEGY_INPUT_AFTER_DECISION_TIME" in machine.log


def test_a_missed_scoring_step_blocks_the_decision_and_uses_no_older_session(
    machine: Machine,
) -> None:
    machine.run_daily_at(ny(PREVIOUS, "08:30:00"))

    code = machine.tick_at(ny(DECISION, "16:00:01"))

    assert machine.store.snapshots(PREVIOUS)
    assert (code, machine.decision, len(machine.alerts)) == (tick.EXIT_BLOCKED, None, 1)
    assert machine.ran == ["paper-ops run-due --mode OBSERVE_ONLY"]
    assert machine.store.snapshots() == []


def test_a_failed_scoring_step_alerts_once_and_the_decision_then_blocks(machine: Machine) -> None:
    machine.vendor.rejects_credentials = True

    scored_exit = machine.tick_at(ny(DECISION, "08:30:01"))
    alerts_before_the_close = len(machine.alerts)
    decided_exit = machine.tick_at(ny(DECISION, "16:00:01"))

    assert (scored_exit, alerts_before_the_close) == (tick.EXIT_FAILED, 1)
    assert "FAILED: run-daily exited 1 on the PRE_DECISION_SCORE step" in machine.alerts[0]
    assert (decided_exit, machine.decision) == (tick.EXIT_BLOCKED, None)


# --------------------------------------------------------------------------- #
# What did not change
# --------------------------------------------------------------------------- #


def _bundle(calculated_at: str) -> StrategyInputBundle:
    return StrategyInputBundle(
        as_of=DECISION.isoformat(),
        score_version="COMPOUNDER_V1_2",
        universe_fingerprint="universe-1",
        records=(
            StrategyInputRecord(
                identity=SecurityIdentity(kind="COMPANY", identity_id=1),
                final_score=90.0,
                scoring_status="SCORED",
                freshness="CURRENT",
                score_date=DECISION.isoformat(),
                score_version="COMPOUNDER_V1_2",
                calculated_at=calculated_at,
                source_fingerprint="fp-1",
            ),
        ),
    )


CUTOFF = "2027-01-29T16:00:00-05:00"


def test_a_score_computed_at_the_cutoff_is_admitted() -> None:
    _bundle("2027-01-29T21:00:00+00:00").require_admissible(decision_at=CUTOFF)


def test_a_score_computed_one_second_after_the_cutoff_is_refused() -> None:
    late = _bundle("2027-01-29T21:00:01+00:00")

    with pytest.raises(StrategyError, match="STRATEGY_INPUT_AFTER_DECISION_TIME"):
        late.require_admissible(decision_at=CUTOFF)


def test_the_bound_score_availability_profile_is_unchanged() -> None:
    # Bound into the runtime: a change here is a rebind, never an edit.
    assert (
        fingerprint_of(score_availability_profile())
        == "f705d361b449e857168718eec228bb90e8ff800c18fce04adced7349b2f9be26"
    )


# --------------------------------------------------------------------------- #
# The docs
# --------------------------------------------------------------------------- #


def test_the_scheduling_how_to_enables_the_prescore_timer() -> None:
    page = (ROOT / "docs" / "how-to" / "schedule-paper-operations.md").read_text(encoding="utf-8")

    assert "enable --now alphatrader-tick-prescore.timer" in page


def test_the_runbook_says_when_the_session_may_be_scored_by_hand() -> None:
    page = (ROOT / "docs" / "how-to" / "operate-paper-trading.md").read_text(encoding="utf-8")

    assert "run-daily --skip-fundamentals --bars-before-score-date" in page
    assert "Never score by hand between 09:25" in page
