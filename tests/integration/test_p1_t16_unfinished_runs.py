"""P1-T16 — every run that did not complete is reported, and a kill says what it does.

A run that ended `KILLED`, `PAUSED`, `BLOCKED` or `MISSED` without raising made
`paper-ops run-due` print its status and exit 0, so the P1-T6 tick logged `ok`
and the owner heard nothing. And `paper-ops kill` said owned open orders were
cancelled, when nothing on the runtime path cancels anything.

These tests drive the real `paper-ops run-due` and `paper-ops kill` through
Typer's runner over a temporary operations root, with a scripted paper venue
under the real transport. The tick is driven with that real `run-due` output.
Nothing reads `.env`, a real root or a network.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import SecretStr

from stock_screener.paper_operations import KillSwitchStore, RunStatus
from stock_screener.paper_runtime import write_risk_policy, write_symbol_mapping
from stock_screener.paper_runtime.operational_calendar import operational_calendar

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from types import ModuleType

pytestmark = pytest.mark.integration

PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
SYMBOLS: dict[int, str] = {1: "AAA", 2: "BBB", 3: "CCC"}
NEW_YORK = ZoneInfo("America/New_York")
#: An instant the 12:00 observation slot is open: a Thursday, mid-month.
NOON = datetime(2026, 11, 12, 12, 0, 30, tzinfo=NEW_YORK)
#: An instant no slot is open.
EVENING = datetime(2026, 11, 12, 19, 0, 0, tzinfo=NEW_YORK)
ANSI = re.compile(r"\x1b\[[0-9;]*m")
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "alphatrader_tick.py"
#: What makes a sentence about cancelling a denial or the owner's own step,
#: rather than a claim that the kill cancels something.
NOT_A_CLAIM = ("nothing", "no order", "broker")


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

    database_url: str = "sqlite:///unused.db"
    benchmark_symbol: str = "SPY"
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
    """A scripted Alpaca PAPER endpoint. A clean account holds nothing."""

    positions: dict[str, str] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)

    def client(self) -> httpx.Client:
        """An HTTP client whose network is this script."""
        return httpx.Client(
            base_url=PAPER, transport=httpx.MockTransport(self._handle), timeout=5.0
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        """Answer one request."""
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
        if request.url.path == "/v2/positions":
            return httpx.Response(
                200,
                json=[
                    {"symbol": symbol, "qty": qty, "side": "long"}
                    for symbol, qty in sorted(self.positions.items())
                ],
            )
        if request.url.path == "/v2/orders":
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={})


@dataclass
class CliRun:
    """What one command invocation printed."""

    exit_code: int
    output: str

    @property
    def refusal_lines(self) -> list[str]:
        """The one-line refusals and failures the command printed."""
        return [
            line
            for line in self.output.splitlines()
            if line.startswith(("BLOCKED:", "STOPPED:", "FAILED:"))
        ]


@dataclass
class Harness:
    """A bootstrapped, armed, active runtime root and the real commands over it."""

    runtime: Any
    monkeypatch: pytest.MonkeyPatch
    tmp_path: Path
    venue: ScriptedVenue = field(default_factory=ScriptedVenue)
    real_operations: Any = None

    def __post_init__(self) -> None:
        """Hold the production composition before any invocation replaces it."""
        from stock_screener.paper_runtime import composition

        self.real_operations = composition.compose_operations

    @property
    def root(self) -> Path:
        """The operations root."""
        return Path(self.runtime.root)

    def invoke(self, *argv: str, at: datetime = NOON) -> CliRun:
        """Invoke a real `stock-screener` command at an instant."""
        from typer.testing import CliRunner

        import stock_screener.cli as cli
        import stock_screener.paper_operations as operations
        from stock_screener.cli import app
        from stock_screener.paper_runtime import composition

        real_operations = self.real_operations
        venue = self.venue

        def operate_offline(**kwargs: Any) -> Any:
            return real_operations(
                **kwargs,
                client=venue.client(),
                marks={f"COMPANY:{key}": Decimal("100.00") for key in SYMBOLS},
            )

        def no_bundle(session: str) -> Any:
            raise AssertionError(f"an observation asked for the {session} cross-section")

        self.runtime.clock.set(at.isoformat())
        self.monkeypatch.setattr(cli, "_bootstrap", FakeSettings)
        self.monkeypatch.setattr(cli, "_git_commit", lambda: "3e254a2")
        self.monkeypatch.setattr(cli, "_runtime_bundle_reader", lambda _settings: no_bundle)
        self.monkeypatch.setattr(operations, "SystemClock", lambda: self.runtime.clock)
        self.monkeypatch.setattr(composition, "compose_operations", operate_offline)
        self.monkeypatch.chdir(self.tmp_path)  # the root is tmp_path / ".operations"
        result = CliRunner().invoke(app, list(argv), env={"COLUMNS": "250"})
        return CliRun(exit_code=result.exit_code, output=ANSI.sub("", result.output))

    def run_due(self, mode: str = "OBSERVE_ONLY", *, at: datetime = NOON) -> CliRun:
        """Invoke the real `paper-ops run-due`."""
        return self.invoke("paper-ops", "run-due", "--mode", mode, at=at)


@pytest.fixture
def harness(paper_runtime: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Harness:
    """The shared armed and active root, with its risk policy and mapping authored."""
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
    return Harness(runtime=paper_runtime, monkeypatch=monkeypatch, tmp_path=tmp_path)


def cancellation_claims(text: str) -> list[str]:
    """Every sentence that mentions cancelling and is not a denial.

    A sentence about cancelling must say nothing is cancelled, or send the owner
    to the broker's own dashboard. Any other mention is a claim.
    """
    flat = " ".join(re.sub(r"[│╭╮╰╯─]", " ", text).split())
    return [
        sentence.strip()
        for sentence in re.split(r"[.;:]\s", flat)
        if "cancel" in sentence.lower()
        and not any(marker in sentence.lower() for marker in NOT_A_CLAIM)
    ]


def _status(run: CliRun) -> str:
    match = re.search(r"^\s*status\s+:\s+(\S+)\s*$", run.output, re.M)
    assert match is not None, run.output
    return match.group(1)


# --------------------------------------------------------------------------- #
# AC1 — a run that did not complete exits 1 with one BLOCKED: <status>: line
# --------------------------------------------------------------------------- #


def test_a_killed_run_exits_one_with_one_blocked_line(harness: Harness) -> None:
    harness.runtime.kill()

    run = harness.run_due()

    assert (run.exit_code, _status(run)) == (1, "KILLED")
    assert run.refusal_lines == ["BLOCKED: KILLED: KILLED: OPERATOR_KILL"]
    assert run.output.rstrip().splitlines()[-1] == "BLOCKED: KILLED: KILLED: OPERATOR_KILL"


def test_a_runtime_with_no_kill_switch_record_is_reported_by_its_reason(harness: Harness) -> None:
    (harness.root / "kill_switch.json").unlink()

    run = harness.run_due()

    assert run.exit_code == 1
    assert run.refusal_lines == ["BLOCKED: KILLED: KILLED: CONTROL_STATE_UNVERIFIABLE"]


def test_a_paused_run_exits_one_naming_the_pause(harness: Harness) -> None:
    """The coordinator records a paused run as `KILLED`; the reason says paused."""
    KillSwitchStore(harness.root).pause(clock=harness.runtime.clock, reason_code="OPERATOR_PAUSE")

    run = harness.run_due()

    assert run.exit_code == 1
    assert run.refusal_lines == ["BLOCKED: KILLED: PAUSED: OPERATOR_PAUSE"]


def test_a_blocked_run_exits_one_naming_the_gates_that_refused(harness: Harness) -> None:
    harness.venue.positions = {"AAA": "5"}

    run = harness.run_due("EXTERNAL_PAPER")

    assert (run.exit_code, _status(run)) == (1, "BLOCKED")
    [line] = run.refusal_lines
    assert line.startswith("BLOCKED: BLOCKED: ")
    assert "BLOCKED_RECONCILIATION_BREAK" in line


def test_rerunning_a_blocked_slot_exits_one_again_and_retries_nothing(harness: Harness) -> None:
    harness.runtime.kill()
    harness.run_due()
    calls_before = list(harness.venue.calls)

    run = harness.run_due()

    assert run.exit_code == 1
    [line] = run.refusal_lines
    assert line.startswith("BLOCKED: KILLED: RUN_ALREADY_COMPLETED: ")
    mutating = [call for call in harness.venue.calls[len(calls_before) :] if "GET" not in call]
    assert mutating == []


def test_a_completed_run_exits_zero_with_no_refusal_line(harness: Harness) -> None:
    run = harness.run_due()

    assert (run.exit_code, _status(run)) == (0, "COMPLETED_OBSERVE_ONLY")
    assert run.refusal_lines == []


def test_no_slot_due_still_exits_zero(harness: Harness) -> None:
    run = harness.run_due(at=EVENING)

    assert run.exit_code == 0
    assert run.refusal_lines == []


@dataclass(frozen=True)
class _Report:
    status: RunStatus
    blockers: tuple[str, ...] = ()


@pytest.mark.parametrize(
    ("status", "line"),
    [
        (RunStatus.COMPLETED_NO_ACTION, None),
        (RunStatus.COMPLETED_PAPER_EXECUTION, None),
        (RunStatus.COMPLETED_OBSERVE_ONLY, None),
        (RunStatus.BLOCKED, "BLOCKED: BLOCKED: why"),
        (RunStatus.KILLED, "BLOCKED: KILLED: why"),
        (RunStatus.PAUSED, "BLOCKED: PAUSED: why"),
        (RunStatus.MISSED, "BLOCKED: MISSED: why"),
        (RunStatus.FAILED, "FAILED: FAILED: why"),
        (RunStatus.RECOVERED, "FAILED: RECOVERED: why"),
    ],
)
def test_every_status_that_is_not_completed_has_one_line(
    status: RunStatus, line: str | None
) -> None:
    from stock_screener.cli import _unfinished_run_line

    assert _unfinished_run_line(_Report(status, ("why",))) == line


def test_a_report_without_a_reason_is_not_given_one() -> None:
    from stock_screener.cli import _unfinished_run_line

    assert _unfinished_run_line(_Report(RunStatus.KILLED)) == "BLOCKED: KILLED"


def test_several_reasons_stay_on_one_line() -> None:
    from stock_screener.cli import _unfinished_run_line

    line = _unfinished_run_line(_Report(RunStatus.BLOCKED, ("A: X", "B: Y")))

    assert line == "BLOCKED: BLOCKED: A: X; B: Y"


# --------------------------------------------------------------------------- #
# AC2 — the tick, given that output, alerts once and does not retry
# --------------------------------------------------------------------------- #


@dataclass
class _Tick:
    """The real tick over the real `run-due`, with alerts recorded."""

    harness: Harness
    ran: list[tuple[str, ...]] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)

    def run_command(self, argv: Sequence[str], on_line: Callable[[str], None]) -> int:
        self.ran.append(tuple(argv))
        args = list(argv[list(argv).index("stock-screener") + 1 :])
        result = self.harness.invoke(*args)
        for line in result.output.splitlines():
            on_line(line)
        return result.exit_code

    def send_alert(self, argv: Sequence[str], message: str) -> str:
        self.alerts.append(message)
        return "alert sent"

    def run(self, tmp_path: Path) -> int:
        tmp_path.mkdir(parents=True, exist_ok=True)
        config = tmp_path / "tick.toml"
        config.write_text(
            'mode = "OBSERVE_ONLY"\nalert_command = ["/opt/notify"]\n', encoding="utf-8"
        )
        paths = tick.TickPaths(
            config=config, log_dir=tmp_path / "logs", lock=tmp_path / "logs" / "tick.lock", uv="uv"
        )
        environment = tick.TickEnvironment(
            clock=lambda: NOON,
            clock_synchronised=lambda: True,
            run_command=self.run_command,
            send_alert=self.send_alert,
            calendar=operational_calendar(),
        )
        code: int = tick.run_tick(paths, environment)
        return code


def test_the_tick_alerts_once_on_a_killed_run_and_does_not_retry(
    harness: Harness, tmp_path: Path
) -> None:
    harness.runtime.kill()
    runner = _Tick(harness)

    code = runner.run(tmp_path / "tick")

    assert code == tick.EXIT_BLOCKED
    assert len(runner.ran) == 1
    assert len(runner.alerts) == 1
    assert "BLOCKED: run-due BLOCKED KILLED on the SESSION_OBSERVATION slot" in runner.alerts[0]


def test_the_tick_does_not_alert_on_a_completed_run(harness: Harness, tmp_path: Path) -> None:
    runner = _Tick(harness)

    code = runner.run(tmp_path / "tick")

    assert (code, runner.alerts) == (0, [])


# --------------------------------------------------------------------------- #
# AC3 — the kill claims nothing is cancelled
# --------------------------------------------------------------------------- #


def test_the_kill_output_claims_no_cancellation(harness: Harness) -> None:
    run = harness.invoke("paper-ops", "kill", "--confirm", "--reason", "testing")

    assert run.exit_code == 0, run.output
    assert cancellation_claims(run.output) == []
    assert "Nothing is sent to the venue" in run.output
    assert "broker's dashboard" in run.output


def test_the_kill_refusal_and_help_claim_no_cancellation(harness: Harness) -> None:
    refusal = harness.invoke("paper-ops", "kill")
    help_text = harness.invoke("paper-ops", "kill", "--help")

    for output in (refusal.output, help_text.output):
        assert cancellation_claims(output) == []
        assert "cancels nothing at the venue" in " ".join(output.split())


def test_a_kill_with_no_detail_records_no_cancellation_claim(harness: Harness) -> None:
    switch = KillSwitchStore(harness.root).kill(
        clock=harness.runtime.clock, reason_code="OPERATOR_KILL"
    )

    assert cancellation_claims(switch.detail) == []
    assert "Nothing is cancelled at the venue" in switch.detail


def test_the_claim_pattern_catches_the_old_wording() -> None:
    """The pattern is not vacuous: it rejects what the kill used to say."""
    for old in (
        "owned open orders    : cancellation is attempted by the coordinator",
        "new submissions blocked; owned open orders will be cancelled.",
        "this durably stops paper operations and cancels orders this system placed",
    ):
        assert cancellation_claims(old) != []
