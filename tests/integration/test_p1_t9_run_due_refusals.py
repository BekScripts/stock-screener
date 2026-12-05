"""P1-T9 — `run-due` reports a strategy refusal as a blocked run, with its cause.

In `OBSERVE_ONLY` the coordinator still calls the planner when health fails, so a
decision slot with no stored snapshot reaches the strategy, which refuses with
`StrategyError`. `paper-ops run-due` caught only `OperationsError` and
`RuntimeBindingError`, so the operator got a traceback and the run journal was
left with a run that never ended. And `REQUIRED_INPUTS_PRESENT` said only
"missing", whether the reader was absent, the store unreadable or the session
simply without a snapshot — three faults with three different repairs.

These tests drive the real `paper-ops run-due` command through Typer's runner,
the production composition root and the real coordinator, against a temporary
operations root, an in-memory score store and a scripted paper venue. The
command's settings, calendar, schedule, score reader, clock and HTTP client are
the seams replaced; nothing reads `.env`, a real root or a network.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from pydantic import SecretStr

from stock_screener.paper_operations import Code, OperationsMode
from stock_screener.paper_runtime import write_risk_policy, write_symbol_mapping
from stock_screener.paper_runtime.composition import compose_operations
from stock_screener.strategies import load_bundle

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
#: 16:00 New York on the month-end session: the decision slot.
DECISION_NOW = "2026-10-30T20:00:30+00:00"
SYMBOLS: dict[int, str] = {1: "AAA", 2: "BBB", 3: "CCC"}
INPUT_NAME = "compounder_score_cross_section"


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
class ScriptedVenue:
    """A scripted Alpaca PAPER endpoint for a clean, empty account."""

    calls: list[dict[str, Any]] = field(default_factory=list)

    def client(self) -> httpx.Client:
        """An HTTP client whose network is this script."""
        return httpx.Client(
            base_url=PAPER, transport=httpx.MockTransport(self._handle), timeout=5.0
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        """Answer one read; a clean account holds nothing."""
        body = json.loads(request.content) if request.content else {}
        self.calls.append({"method": request.method, "path": request.url.path, "json": body})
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


def author_operator_inputs(root: Path) -> None:
    """Author the risk policy and symbol mapping a runtime needs to compose."""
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


def stored_reader(db: Session) -> Callable[[str], Any]:
    """The production reader's behaviour over a test database with no snapshot."""

    def read(session: str) -> Any:
        return load_bundle(db, score_date=date.fromisoformat(session))

    return read


def unreadable_store(session: str) -> Any:
    """A score store whose database cannot be reached."""
    from sqlalchemy.exc import OperationalError

    raise OperationalError(
        "SELECT * FROM score_snapshots",
        {},
        Exception("could not connect to postgresql://scores:hunter2@db.internal/scores"),
    )


@dataclass
class CliRun:
    """What one `paper-ops run-due` invocation printed and left behind."""

    exit_code: int
    output: str
    exception: BaseException | None
    venue: ScriptedVenue

    @property
    def refusal_lines(self) -> list[str]:
        """The one-line refusals the command printed."""
        return [
            line for line in self.output.splitlines() if line.startswith(("BLOCKED:", "STOPPED:"))
        ]


def run_due_command(
    paper_runtime: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    mode: str,
    reader: Any,
) -> CliRun:
    """Invoke the real `paper-ops run-due` at the decision slot.

    Replaced: the settings (so nothing reads `.env`), the calendar and schedule
    (pinned to the fixture's, which `presence_check` composes over too), the
    score reader, the clock, and the composition's HTTP client. The command, the
    composition root, the coordinator and the planner are the production ones.
    """
    from typer.testing import CliRunner

    import stock_screener.cli as cli
    import stock_screener.paper_operations as operations
    from stock_screener.cli import app
    from stock_screener.paper_runtime import composition

    author_operator_inputs(paper_runtime.root)
    paper_runtime.clock.set(DECISION_NOW)
    venue = ScriptedVenue()
    real_compose = composition.compose_operations

    def compose_offline(**kwargs: Any) -> Any:
        return real_compose(
            **kwargs,
            client=venue.client(),
            marks={f"COMPANY:{key}": Decimal("100.00") for key in SYMBOLS},
        )

    monkeypatch.setattr(cli, "_bootstrap", FakeSettings)
    monkeypatch.setattr(cli, "_runtime_calendar", lambda *_a, **_k: paper_runtime.calendar)
    monkeypatch.setattr(cli, "_runtime_schedule", lambda _calendar: paper_runtime.schedule)
    monkeypatch.setattr(cli, "_runtime_bundle_reader", lambda _settings: reader)
    monkeypatch.setattr(cli, "_git_commit", lambda: "3e254a2")
    monkeypatch.setattr(operations, "SystemClock", lambda: paper_runtime.clock)
    monkeypatch.setattr(composition, "compose_operations", compose_offline)
    monkeypatch.chdir(tmp_path)  # the fixture's root is tmp_path / ".operations"

    result = CliRunner().invoke(app, ["paper-ops", "run-due", "--mode", mode])
    return CliRun(
        exit_code=result.exit_code,
        output=result.output,
        exception=result.exception,
        venue=venue,
    )


def run_journal(root: Path) -> list[Any]:
    """Every entry in the operations run journal, in order."""
    from stock_screener.paper_operations.run_journal import OperationsRunJournal

    return list(OperationsRunJournal(root).entries())


def presence_check(paper_runtime: Any, *, bundle_for: Any) -> Any:
    """The `REQUIRED_INPUTS_PRESENT` check at the decision slot."""
    author_operator_inputs(paper_runtime.root)
    paper_runtime.clock.set(DECISION_NOW)
    slot = paper_runtime.schedule.slot_for(DECISION_NOW)
    composition = compose_operations(
        settings=FakeSettings(),
        root=paper_runtime.root,
        binding=paper_runtime.binding,
        slot=slot,
        schedule=paper_runtime.schedule,
        calendar=paper_runtime.calendar,
        mode=OperationsMode.EXTERNAL_PAPER,
        clock=paper_runtime.clock,
        code_commit="3e254a2",
        bundle_for=bundle_for,
        client=ScriptedVenue().client(),
        marks={f"COMPANY:{key}": Decimal("100.00") for key in SYMBOLS},
    )
    try:
        report = composition.coordinator.evaluate_health(
            run_id=composition.run_id,
            mode=OperationsMode.EXTERNAL_PAPER,
            account=composition.binding.account_binding_fingerprint,
            now=DECISION_NOW,
        )
    finally:
        composition.close()
    return next(check for check in report.checks if check.name == "REQUIRED_INPUTS_PRESENT")


# --------------------------------------------------------------------------- #
# AC1, AC2 — a strategy refusal is a refused run, not a crash
# --------------------------------------------------------------------------- #


def test_observe_only_run_due_with_no_snapshot_prints_one_refusal_line(
    paper_runtime: Any, session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    run = run_due_command(
        paper_runtime, monkeypatch, tmp_path, mode="OBSERVE_ONLY", reader=stored_reader(session)
    )

    assert run.exit_code != 0
    assert len(run.refusal_lines) == 1, run.output
    assert run.refusal_lines[0].startswith("BLOCKED: STRATEGY_INPUT_INCOMPLETE")


def test_observe_only_run_due_with_no_snapshot_prints_no_traceback(
    paper_runtime: Any, session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    run = run_due_command(
        paper_runtime, monkeypatch, tmp_path, mode="OBSERVE_ONLY", reader=stored_reader(session)
    )

    # A typer.Exit surfaces as SystemExit; an escaped refusal would surface as
    # the StrategyError itself, with its traceback.
    assert isinstance(run.exception, SystemExit)
    assert "Traceback" not in run.output


def test_the_refused_run_is_recorded_as_blocked_with_the_code(
    paper_runtime: Any, session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    run_due_command(
        paper_runtime, monkeypatch, tmp_path, mode="OBSERVE_ONLY", reader=stored_reader(session)
    )

    entries = run_journal(paper_runtime.root)
    blocked = [
        entry
        for entry in entries
        if str(entry.event_type) == "RUN_STATE_CHANGED" and str(entry.to_state) == "BLOCKED"
    ]
    completed = [entry for entry in entries if str(entry.event_type) == "RUN_COMPLETED"]
    assert len(blocked) == 1
    assert blocked[0].detail.startswith("STRATEGY_INPUT_INCOMPLETE:")
    assert [entry.detail for entry in completed] == ["status BLOCKED"]
    assert completed[0].run_id == blocked[0].run_id


def test_external_paper_run_due_is_still_stopped_by_the_gate_first(
    paper_runtime: Any, session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # P1-T2's behaviour, unchanged: the presence gate blocks the run, the
    # planner is never called, so no strategy refusal reaches the journal.
    # Since P1-T16 the blocked run is reported in the run status's own line,
    # naming the gates that refused, rather than exiting 0 with none.
    run = run_due_command(
        paper_runtime, monkeypatch, tmp_path, mode="EXTERNAL_PAPER", reader=stored_reader(session)
    )

    details = [entry.detail for entry in run_journal(paper_runtime.root)]
    assert "status      : BLOCKED" in run.output
    assert run.exit_code == 1
    assert run.refusal_lines == [
        "BLOCKED: BLOCKED: REQUIRED_INPUTS_PRESENT: REQUIRED_OPERATIONAL_INPUT_MISSING; "
        "REQUIRED_INPUTS_FRESH: STALE_OPERATIONAL_INPUT"
    ]
    assert not any("STRATEGY_INPUT_INCOMPLETE" in detail for detail in details)
    assert "status BLOCKED" in details


def test_an_undeclared_error_from_the_planner_still_surfaces(
    paper_runtime: Any, session: Session
) -> None:
    # Only the declared refusal is caught. Anything else is a fault and must
    # not be dressed up as a blocked run.
    author_operator_inputs(paper_runtime.root)
    paper_runtime.clock.set(DECISION_NOW)
    composition = compose_operations(
        settings=FakeSettings(),
        root=paper_runtime.root,
        binding=paper_runtime.binding,
        slot=paper_runtime.schedule.slot_for(DECISION_NOW),
        schedule=paper_runtime.schedule,
        calendar=paper_runtime.calendar,
        mode=OperationsMode.OBSERVE_ONLY,
        clock=paper_runtime.clock,
        code_commit="3e254a2",
        bundle_for=stored_reader(session),
        client=ScriptedVenue().client(),
    )

    def broken(**_kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("a defect, not a refusal")

    try:
        with pytest.raises(RuntimeError, match="a defect"):
            composition.coordinator.run_due(
                mode=OperationsMode.OBSERVE_ONLY, plan_and_submit=broken
            )
    finally:
        composition.close()

    assert not any(str(entry.to_state) == "BLOCKED" for entry in run_journal(paper_runtime.root))


# --------------------------------------------------------------------------- #
# AC3 — why the decision input is missing
# --------------------------------------------------------------------------- #


def test_a_missing_reader_is_named_as_a_composition_fault(paper_runtime: Any) -> None:
    check = presence_check(paper_runtime, bundle_for=None)

    assert check.passed is False
    assert check.reason_code == Code.REQUIRED_OPERATIONAL_INPUT_MISSING
    assert f"{INPUT_NAME}: no score reader was composed for this run" in check.detail


def test_an_unreadable_store_is_named_without_its_message(paper_runtime: Any) -> None:
    check = presence_check(paper_runtime, bundle_for=unreadable_store)

    assert check.passed is False
    assert check.reason_code == Code.REQUIRED_OPERATIONAL_INPUT_MISSING
    assert f"{INPUT_NAME}: the score store could not be read (OperationalError)" in check.detail
    # The database error's text can carry a connection string; it is not echoed.
    assert "hunter2" not in check.detail
    assert "postgresql://" not in check.detail


def test_a_session_with_no_snapshot_is_named_with_the_session(
    paper_runtime: Any, session: Session
) -> None:
    check = presence_check(paper_runtime, bundle_for=stored_reader(session))

    assert check.passed is False
    assert check.reason_code == Code.REQUIRED_OPERATIONAL_INPUT_MISSING
    assert f"{INPUT_NAME}: the score store holds no snapshot for session 2026-10-30" in check.detail


def test_the_presence_check_keeps_its_name_and_missing_list(
    paper_runtime: Any, session: Session
) -> None:
    check = presence_check(paper_runtime, bundle_for=stored_reader(session))

    assert check.name == "REQUIRED_INPUTS_PRESENT"
    assert check.detail.startswith(f"missing: ['{INPUT_NAME}'].")
