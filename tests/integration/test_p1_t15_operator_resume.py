"""P1-T15 — the operator's way back to `ACTIVE`, and incident resolution.

No command could take the runtime out of `KILLED` or `PAUSED`, or resolve an
incident, so a runtime with no kill-switch record — the real one's state —
ended every run `KILLED`, in `OBSERVE_ONLY` too.

These tests drive the real `paper-ops resume`, `paper-ops incident` and
`paper-ops run-due` commands through Typer's runner, against a temporary
operations root bootstrapped by the shared fixture. The seams replaced are the
settings, the clock, the score reader and the HTTP client under the real
transport, so nothing reads `.env`, a real root or a network. Every request the
commands send is counted at that client.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from pydantic import SecretStr

from stock_screener.paper_operations import (
    Code,
    IncidentStatus,
    IncidentStore,
    KillState,
    KillSwitchStore,
    OperationsError,
)
from stock_screener.paper_runtime import (
    ResumeEvidence,
    authorize_resume,
    gather_resume_evidence,
    resume_operations,
    write_risk_policy,
    write_symbol_mapping,
)

if TYPE_CHECKING:
    from collections.abc import Callable

pytestmark = pytest.mark.integration

PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
SYMBOLS: dict[int, str] = {1: "AAA", 2: "BBB", 3: "CCC"}
REPO = Path(__file__).resolve().parents[2]
ANSI = re.compile(r"\x1b\[[0-9;]*m")
#: An instant the 12:00 observation slot is open: a Thursday, mid-month.
NOON = "2026-11-12T12:00:30-05:00"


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
    """A scripted Alpaca PAPER endpoint. A clean account holds nothing.

    Attributes:
        positions: What the venue says it holds, by symbol.
        unreachable: Refuse every connection, as a network outage would.
        calls: `METHOD path` for every request that reached it.
    """

    positions: dict[str, str] = field(default_factory=dict)
    unreachable: bool = False
    calls: list[str] = field(default_factory=list)

    def client(self) -> httpx.Client:
        """An HTTP client whose network is this script."""
        return httpx.Client(
            base_url=PAPER, transport=httpx.MockTransport(self._handle), timeout=5.0
        )

    @property
    def mutating_calls(self) -> list[str]:
        """Every request that was not a read."""
        return [call for call in self.calls if not call.startswith("GET ")]

    def _handle(self, request: httpx.Request) -> httpx.Response:
        """Answer one request."""
        self.calls.append(f"{request.method} {request.url.path}")
        if self.unreachable:
            raise httpx.ConnectError("scripted outage", request=request)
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
    exception: BaseException | None


@dataclass
class Harness:
    """A bootstrapped runtime root and the real commands over it."""

    runtime: Any
    monkeypatch: pytest.MonkeyPatch
    tmp_path: Path
    venue: ScriptedVenue = field(default_factory=ScriptedVenue)
    real_reconciliation: Any = None
    real_operations: Any = None

    def __post_init__(self) -> None:
        """Hold the production compositions before any invocation replaces them."""
        from stock_screener.paper_runtime import composition

        self.real_reconciliation = composition.compose_reconciliation
        self.real_operations = composition.compose_operations

    @property
    def root(self) -> Path:
        """The operations root."""
        return Path(self.runtime.root)

    @property
    def kill_switch_path(self) -> Path:
        """Where the kill switch is recorded."""
        return self.root / "kill_switch.json"

    def remove_kill_switch(self) -> None:
        """Leave the root with no kill-switch record, as the real runtime has."""
        self.kill_switch_path.unlink()

    def incidents(self) -> IncidentStore:
        """The root's incident store."""
        return IncidentStore(self.root)

    def open_incident(
        self, reason: str = Code.BLOCKED_RECONCILIATION_BREAK, subject: str = "COMPANY:1"
    ) -> str:
        """Record an incident through the store a run records it through."""
        return (
            self.incidents()
            .record(
                clock=self.runtime.clock,
                reason_code=reason,
                severity=IncidentStore.severity_for(reason),
                subject=subject,
                account_fingerprint=self.runtime.account,
            )
            .incident_id
        )

    def invoke(self, *argv: str, at: str = NOON) -> CliRun:
        """Invoke a real `stock-screener` command at an instant."""
        from typer.testing import CliRunner

        import stock_screener.cli as cli
        import stock_screener.paper_operations as operations
        from stock_screener.cli import app
        from stock_screener.paper_runtime import composition

        real_reconciliation = self.real_reconciliation
        real_operations = self.real_operations
        venue = self.venue

        def reconcile_offline(**kwargs: Any) -> Any:
            return real_reconciliation(**kwargs, client=venue.client())

        def operate_offline(**kwargs: Any) -> Any:
            return real_operations(
                **kwargs,
                client=venue.client(),
                marks={f"COMPANY:{key}": Decimal("100.00") for key in SYMBOLS},
            )

        self.runtime.clock.set(at)
        self.monkeypatch.setattr(cli, "_bootstrap", FakeSettings)
        self.monkeypatch.setattr(cli, "_git_commit", lambda: "3e254a2")
        self.monkeypatch.setattr(cli, "_runtime_bundle_reader", lambda _settings: no_bundle)
        self.monkeypatch.setattr(operations, "SystemClock", lambda: self.runtime.clock)
        self.monkeypatch.setattr(composition, "compose_reconciliation", reconcile_offline)
        self.monkeypatch.setattr(composition, "compose_operations", operate_offline)
        self.monkeypatch.chdir(self.tmp_path)  # the root is tmp_path / ".operations"
        result = CliRunner().invoke(app, list(argv), env={"COLUMNS": "250"})
        return CliRun(
            exit_code=result.exit_code,
            output=ANSI.sub("", result.output),
            exception=result.exception,
        )


@pytest.fixture
def harness(paper_runtime: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Harness:
    """A bootstrapped, armed root whose risk policy and venue mapping are authored."""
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


def no_bundle(session: str) -> Any:
    """The score reader: an observation reads no cross-section, so none exists."""
    raise AssertionError(f"an observation asked for the {session} cross-section")


def snapshot(root: Path) -> dict[str, bytes]:
    """Every file under a directory, with its bytes."""
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


# --------------------------------------------------------------------------- #
# AC1 — the first start: no record, clean, resumed, and the next run is not KILLED
# --------------------------------------------------------------------------- #


def test_a_runtime_with_no_kill_switch_record_is_resumed_to_active(harness: Harness) -> None:
    harness.remove_kill_switch()

    run = harness.invoke("paper-ops", "resume", "--confirm")

    assert run.exit_code == 0, run.output
    switch = KillSwitchStore(harness.root).current()
    assert (switch.state, switch.reason_code, switch.changed_by) == (
        KillState.ACTIVE,
        "OPERATOR_RESUMED",
        "OPERATOR",
    )
    assert switch.account_binding_fingerprint == harness.runtime.account
    assert "RESUMED: KILLED -> ACTIVE (OPERATOR_RESUMED)" in run.output


def test_after_a_resume_the_next_observe_only_run_is_not_killed(harness: Harness) -> None:
    harness.remove_kill_switch()
    harness.invoke("paper-ops", "resume", "--confirm")

    run = harness.invoke("paper-ops", "run-due", "--mode", "OBSERVE_ONLY")

    assert run.exit_code == 0, run.output
    status = re.search(r"status\s+:\s+(\S+)", run.output)
    assert status is not None, run.output
    assert status.group(1) != "KILLED"
    assert status.group(1).startswith("COMPLETED")


def test_without_a_resume_the_same_run_is_killed(harness: Harness) -> None:
    """The control for the test above: the run the resume changes."""
    harness.remove_kill_switch()

    run = harness.invoke("paper-ops", "run-due", "--mode", "OBSERVE_ONLY")

    assert "status      : KILLED" in run.output


def test_resume_reports_that_it_does_not_arm(harness: Harness) -> None:
    harness.remove_kill_switch()

    run = harness.invoke("paper-ops", "resume", "--confirm")

    assert "resume does not arm" in run.output
    assert "paper-ops arm --confirm" in run.output


def test_a_killed_runtime_is_resumed_exactly_like_one_with_no_record(harness: Harness) -> None:
    harness.runtime.kill()

    run = harness.invoke("paper-ops", "resume", "--confirm")

    assert run.exit_code == 0, run.output
    assert KillSwitchStore(harness.root).current().state is KillState.ACTIVE


def test_a_paused_runtime_is_resumed(harness: Harness) -> None:
    KillSwitchStore(harness.root).pause(clock=harness.runtime.clock, reason_code="OPERATOR_PAUSE")

    run = harness.invoke("paper-ops", "resume", "--confirm")

    assert run.exit_code == 0, run.output
    assert "RESUMED: PAUSED -> ACTIVE" in run.output


def test_an_active_runtime_has_nothing_to_resume(harness: Harness) -> None:
    before = snapshot(harness.root)

    run = harness.invoke("paper-ops", "resume", "--confirm")

    assert run.exit_code == 0
    assert "already ACTIVE" in run.output
    assert snapshot(harness.root) == before
    assert harness.venue.calls == []


# --------------------------------------------------------------------------- #
# AC2 — refused, naming each reason, with the switch unchanged
# --------------------------------------------------------------------------- #


def _refused(harness: Harness) -> CliRun:
    """Resume with --confirm and assert it was refused with nothing written."""
    before = harness.kill_switch_path.read_bytes() if harness.kill_switch_path.exists() else None

    run = harness.invoke("paper-ops", "resume", "--confirm")

    after = harness.kill_switch_path.read_bytes() if harness.kill_switch_path.exists() else None
    assert run.exit_code == 1, run.output
    assert "REFUSED: KILL_RESUME_NOT_AUTHORIZED" in run.output
    assert after == before
    assert KillSwitchStore(harness.root).current().state is not KillState.ACTIVE
    return run


def test_resume_is_refused_while_a_blocking_incident_is_open(harness: Harness) -> None:
    harness.remove_kill_switch()
    incident_id = harness.open_incident()

    run = _refused(harness)

    assert "1 blocking incident(s) remain open" in run.output
    assert f"blocking incident {incident_id} (BLOCKED_RECONCILIATION_BREAK) is open" in run.output


def test_resume_is_refused_when_the_venue_holds_a_position_the_book_does_not(
    harness: Harness,
) -> None:
    harness.remove_kill_switch()
    harness.venue.positions = {"AAA": "5"}

    run = _refused(harness)

    assert "the reconciliation verdict is BREAKS_BLOCKING" in run.output


def test_resume_is_refused_when_the_venue_cannot_be_reached(harness: Harness) -> None:
    harness.remove_kill_switch()
    harness.venue.unreachable = True

    run = _refused(harness)

    assert "the paper venue could not be read" in run.output
    assert "scripted outage" not in run.output


def test_resume_is_refused_when_the_book_cannot_be_read(harness: Harness) -> None:
    harness.remove_kill_switch()
    ledger = sorted((harness.root / "runtime" / "portfolio").rglob("*.json"))
    assert ledger, "the fixture's book has no records to damage"
    ledger[-1].write_text("{not json", encoding="utf-8")

    run = _refused(harness)

    assert "the bound accounting ledger does not verify" in run.output


def test_resume_is_refused_while_owned_orders_are_unresolved_at_the_venue(
    harness: Harness,
) -> None:
    KillSwitchStore(harness.root).record_cancellation_outcome(
        clock=harness.runtime.clock, cancelled=(), unresolved=("ord-2",)
    )

    run = _refused(harness)

    assert "owned orders remain unresolved at the venue ['ord-2']" in run.output


def test_resume_stops_on_an_incident_record_it_cannot_read(harness: Harness) -> None:
    harness.remove_kill_switch()
    incident_id = harness.open_incident()
    (harness.root / "incidents" / f"{incident_id}.json").write_text("{}", encoding="utf-8")

    run = harness.invoke("paper-ops", "resume", "--confirm")

    assert run.exit_code == 1
    assert run.output.startswith("STOPPED: ")
    assert not harness.kill_switch_path.exists()


def _environment(
    verdict: str = "RECONCILED",
    *,
    proven: bool = True,
    journal: bool = True,
    ledger: bool = True,
    raises: type[Exception] | None = None,
    pending: tuple[str, ...] = (),
    reasons: tuple[str, ...] = (),
) -> Any:
    """A stand-in environment answering with the given evidence."""

    class Environment:
        def require_generations(self) -> None:
            return None

        def verify_local_integrity(self) -> dict[str, Any]:
            return {"execution_journal_verified": journal, "accounting_ledger_verified": ledger}

        def prove_paper_environment(self) -> dict[str, Any]:
            if raises is not None:
                raise raises("unreachable")
            return {"proven": proven}

        def reconcile(self) -> dict[str, Any]:
            return {
                "verdict": verdict,
                "blocking_reasons": list(reasons),
                "pending_settlement_orders": list(pending),
            }

    return Environment()


@pytest.mark.parametrize(
    ("environment", "reason"),
    [
        (
            _environment("PENDING_SETTLEMENT", pending=("ord-1",)),
            "the reconciliation verdict is PENDING_SETTLEMENT; only RECONCILED counts",
        ),
        (
            _environment("BREAKS_BLOCKING", reasons=("a break",)),
            "the reconciliation verdict is BREAKS_BLOCKING; only RECONCILED counts",
        ),
        (
            _environment(
                "BREAKS_BLOCKING",
                reasons=("KeyError: the accounting book could not be loaded or replayed",),
            ),
            "KeyError: the accounting book could not be loaded or replayed",
        ),
        (
            _environment(raises=httpx.ConnectError),
            "the paper venue could not be read (ConnectError)",
        ),
        (_environment(proven=False), "the venue could not be proven to be the bound paper account"),
        (_environment(journal=False), "the bound execution journal does not verify"),
        (_environment(ledger=False), "the bound accounting ledger does not verify"),
    ],
    ids=[
        "pending-settlement",
        "blocking-break",
        "unreadable-book",
        "unreachable-venue",
        "unproven-venue",
        "journal-unverified",
        "ledger-unverified",
    ],
)
def test_only_a_clean_reconciliation_authorises_a_resume(
    tmp_path: Path, environment: Any, reason: str
) -> None:
    root = tmp_path / ".operations"
    root.mkdir()
    evidence = gather_resume_evidence(root=root, environment=environment)

    with pytest.raises(OperationsError, match=Code.KILL_RESUME_NOT_AUTHORIZED):
        authorize_resume(root=root, evidence=evidence)
    assert reason in evidence.refusal_reasons()
    assert not KillSwitchStore(root).path.exists()


def test_a_clean_reconciliation_authorises_a_resume(tmp_path: Path) -> None:
    root = tmp_path / ".operations"
    root.mkdir()

    evidence = gather_resume_evidence(root=root, environment=_environment())

    assert evidence.reconciled
    authorize_resume(root=root, evidence=evidence)


def test_a_switch_that_changed_after_the_evidence_was_gathered_is_not_resumed(
    tmp_path: Path,
) -> None:
    from stock_screener.paper_operations import FakeClock

    root = tmp_path / ".operations"
    root.mkdir()
    clock = FakeClock.at(NOON)
    evidence = gather_resume_evidence(root=root, environment=_environment())
    KillSwitchStore(root).kill(clock=clock, reason_code="OPERATOR_KILL")

    with pytest.raises(OperationsError, match="changed while the evidence was gathered"):
        resume_operations(
            root=root, evidence=evidence, clock=clock, account_binding_fingerprint="acct"
        )
    assert KillSwitchStore(root).current().reason_code == "OPERATOR_KILL"


def test_resume_refuses_an_already_active_switch(tmp_path: Path) -> None:
    from stock_screener.paper_operations import FakeClock

    evidence = ResumeEvidence(
        kill_state="ACTIVE", kill_reason="OPERATOR_RESUMED", kill_state_fingerprint="x"
    )

    with pytest.raises(OperationsError, match="already ACTIVE"):
        resume_operations(
            root=tmp_path / ".operations",
            evidence=evidence,
            clock=FakeClock.at(NOON),
            account_binding_fingerprint="acct",
        )


# --------------------------------------------------------------------------- #
# AC3 — without --confirm nothing on disk changes; AC4 — nothing mutating is sent
# --------------------------------------------------------------------------- #


def test_without_confirm_resume_changes_nothing_on_disk(harness: Harness) -> None:
    harness.remove_kill_switch()
    before = snapshot(harness.tmp_path)

    run = harness.invoke("paper-ops", "resume")

    assert run.exit_code == 0, run.output
    assert "would resume: KILLED -> ACTIVE (OPERATOR_RESUMED)" in run.output
    assert snapshot(harness.tmp_path) == before


def test_a_refused_resume_changes_nothing_on_disk(harness: Harness) -> None:
    harness.runtime.kill()
    harness.open_incident()
    before = snapshot(harness.tmp_path)

    harness.invoke("paper-ops", "resume", "--confirm")

    assert snapshot(harness.tmp_path) == before


@pytest.mark.parametrize("argv", [("--confirm",), ()], ids=["confirmed", "dry-run"])
def test_resume_sends_no_mutating_request(harness: Harness, argv: tuple[str, ...]) -> None:
    harness.remove_kill_switch()

    harness.invoke("paper-ops", "resume", *argv)

    assert harness.venue.calls, "resume never read the venue"
    assert harness.venue.mutating_calls == []


def test_a_confirmed_resume_writes_only_the_kill_switch(harness: Harness) -> None:
    harness.remove_kill_switch()
    before = snapshot(harness.tmp_path)

    harness.invoke("paper-ops", "resume", "--confirm")

    after = snapshot(harness.tmp_path)
    changed = {path for path in before.keys() | after.keys() if before.get(path) != after.get(path)}
    assert changed == {".operations/kill_switch.json"}


# --------------------------------------------------------------------------- #
# AC5 — incidents are acknowledged and resolved by the operator, with a note
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("note", ["", "   "], ids=["empty", "blank"])
def test_resolving_without_a_note_is_refused(harness: Harness, note: str) -> None:
    incident_id = harness.open_incident()
    before = snapshot(harness.root)

    run = harness.invoke("paper-ops", "incident", "resolve", "--id", incident_id, "--note", note)

    assert run.exit_code == 1
    assert "REFUSED: a resolution needs --note" in run.output
    assert snapshot(harness.root) == before


def test_resolving_with_no_note_option_is_a_usage_error(harness: Harness) -> None:
    incident_id = harness.open_incident()

    run = harness.invoke("paper-ops", "incident", "resolve", "--id", incident_id)

    assert run.exit_code == 2
    assert "--note" in run.output
    incident = harness.incidents().get(incident_id)
    assert incident is not None
    assert incident.status is IncidentStatus.OPEN


def test_a_resolved_incident_records_the_operators_note_and_stops_blocking(
    harness: Harness,
) -> None:
    incident_id = harness.open_incident()

    run = harness.invoke(
        "paper-ops", "incident", "resolve", "--id", incident_id, "--note", "moved by hand"
    )

    assert run.exit_code == 0, run.output
    incident = harness.incidents().get(incident_id)
    assert incident is not None
    assert incident.status is IncidentStatus.RESOLVED
    last = incident.history[-1]
    assert (last.actor, last.note, last.at) == ("OPERATOR", "moved by hand", NOON)
    assert harness.incidents().blocking() == ()
    assert "blocks  : no" in run.output


def test_acknowledging_an_incident_leaves_it_blocking(harness: Harness) -> None:
    incident_id = harness.open_incident()

    run = harness.invoke("paper-ops", "incident", "acknowledge", "--id", incident_id)

    assert run.exit_code == 0, run.output
    incident = harness.incidents().get(incident_id)
    assert incident is not None
    assert (incident.status, incident.history[-1].actor) == (
        IncidentStatus.ACKNOWLEDGED,
        "OPERATOR",
    )
    assert [row.incident_id for row in harness.incidents().blocking()] == [incident_id]


def test_an_unknown_incident_is_refused(harness: Harness) -> None:
    run = harness.invoke("paper-ops", "incident", "resolve", "--id", "inc-nope", "--note", "x")

    assert run.exit_code == 1
    assert "there is no incident 'inc-nope'" in run.output


@pytest.mark.parametrize("action", ["acknowledge", "resolve"])
def test_a_resolved_incident_is_not_changed_again(harness: Harness, action: str) -> None:
    incident_id = harness.open_incident()
    harness.invoke("paper-ops", "incident", "resolve", "--id", incident_id, "--note", "done")
    before = snapshot(harness.root)

    run = harness.invoke("paper-ops", "incident", action, "--id", incident_id, "--note", "again")

    assert run.exit_code == 1
    assert "already RESOLVED" in run.output
    assert snapshot(harness.root) == before


def test_resolving_the_blocking_incidents_then_resuming_reaches_active(harness: Harness) -> None:
    """The real runtime's path: killed runs left incidents, which come first."""
    harness.remove_kill_switch()
    harness.invoke("paper-ops", "run-due", "--mode", "OBSERVE_ONLY")
    blocking = [row.incident_id for row in harness.incidents().blocking()]
    assert blocking, "a killed run recorded no incident"
    assert _refused(harness)

    for incident_id in blocking:
        harness.invoke(
            "paper-ops", "incident", "resolve", "--id", incident_id, "--note", "first start"
        )
    run = harness.invoke("paper-ops", "resume", "--confirm")

    assert run.exit_code == 0, run.output
    assert KillSwitchStore(harness.root).current().state is KillState.ACTIVE


def test_show_incidents_prints_what_the_incident_commands_need(harness: Harness) -> None:
    incident_id = harness.open_incident()

    run = harness.invoke("paper-ops", "show-incidents")

    for expected in (
        f"[BLOCKING] {incident_id}  BLOCKED_RECONCILIATION_BREAK",
        "status  : OPEN",
        "opened  : ",
        "blocks  : yes",
    ):
        assert expected in run.output


# --------------------------------------------------------------------------- #
# AC6 — nothing on the run path resumes, acknowledges or resolves
# --------------------------------------------------------------------------- #

#: The operator's commands and the stores' own definitions. Everything else in
#: these packages is on, or reachable from, the run path.
OPERATOR_ONLY = {
    "src/stock_screener/paper_operations/kill_switch.py",
    "src/stock_screener/paper_operations/incidents.py",
    # The drills write to a drill root of their own, never the runtime's.
    "src/stock_screener/paper_operations/drills.py",
    "src/stock_screener/paper_runtime/resume.py",
}
OPERATOR_METHODS = {"activate", "acknowledge", "resolve"}


def _operator_calls(tree: ast.AST) -> list[str]:
    """Calls of `activate`, `acknowledge` or an argument-taking `resolve`.

    `Path.resolve()` takes no argument; `IncidentStore.resolve` takes an id.
    """
    found: list[str] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        name = node.func.attr
        if name not in OPERATOR_METHODS:
            continue
        if name == "resolve" and not node.args and not node.keywords:
            continue
        found.append(f"{name} at line {node.lineno}")
    return found


def _run_path_modules() -> list[Path]:
    modules = [
        *sorted((REPO / "src/stock_screener/paper_operations").glob("*.py")),
        *sorted((REPO / "src/stock_screener/paper_runtime").glob("*.py")),
        REPO / "scripts/alphatrader_tick.py",
    ]
    return [path for path in modules if str(path.relative_to(REPO)) not in OPERATOR_ONLY]


@pytest.mark.parametrize(
    "module", _run_path_modules(), ids=lambda path: str(path.relative_to(REPO))
)
def test_no_run_path_module_resumes_acknowledges_or_resolves(module: Path) -> None:
    tree = ast.parse(module.read_text(encoding="utf-8"))

    assert _operator_calls(tree) == []


def test_the_run_due_command_resumes_acknowledges_and_resolves_nothing() -> None:
    tree = ast.parse((REPO / "src/stock_screener/cli.py").read_text(encoding="utf-8"))
    [command] = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "paper_ops_run_due_command"
    ]

    assert _operator_calls(command) == []


def test_the_tick_runs_no_resume_or_incident_command() -> None:
    source = (REPO / "scripts/alphatrader_tick.py").read_text(encoding="utf-8")

    assert '"resume"' not in source
    assert '"incident"' not in source


def test_the_guard_finds_an_operator_call_when_one_is_present() -> None:
    """The guard is not vacuous: it sees the calls it exists to forbid."""
    tree = ast.parse(
        "store.activate(clock=c)\nstore.resolve('inc-1', clock=c)\nPath('.').resolve()\n"
    )

    assert _operator_calls(tree) == ["activate at line 1", "resolve at line 2"]


def test_a_run_due_never_reaches_the_operator_store_methods(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dynamic side of the guard: patched to fail, they are never reached."""
    harness.remove_kill_switch()
    harness.open_incident()
    reached: list[str] = []

    def forbid(name: str) -> Callable[..., Any]:
        def call(*_args: Any, **_kwargs: Any) -> Any:
            reached.append(name)
            raise AssertionError(name)

        return call

    monkeypatch.setattr(KillSwitchStore, "activate", forbid("activate"))
    monkeypatch.setattr(IncidentStore, "acknowledge", forbid("acknowledge"))
    monkeypatch.setattr(IncidentStore, "resolve", forbid("resolve"))

    harness.invoke("paper-ops", "run-due", "--mode", "OBSERVE_ONLY")

    assert reached == []
    assert len(harness.incidents().blocking()) >= 1
