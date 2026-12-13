"""P2-T7 — the daily digest publishes one day's operations, read only.

The operations root is a real bootstrapped paper root (`paper_runtime`) with
records written through the production stores: a frozen decision, an execution
journal with filled orders, the opening ledger record and reconciliation
reports. File times place each record on the digest's day or the day before.

The records repository is a local clone of a local bare repository, so a push
is a real push that never leaves the temporary directory. The `paper-ops`
commands are fakes at the digest's own boundary, except in the test whose point
is that the real commands leave the root untouched: there they run in process
through Typer's runner, against the temporary root.
"""

from __future__ import annotations

import fcntl
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

import pytest

from stock_screener.config import get_settings

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from types import ModuleType

pytestmark = pytest.mark.integration

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
UNITS = SCRIPTS / "systemd"
DOCS = Path(__file__).resolve().parents[2] / "docs"
MKDOCS = Path(__file__).resolve().parents[2] / "mkdocs.yml"
NEW_YORK = ZoneInfo("America/New_York")
DIGEST_AT = datetime(2026, 12, 15, 16, 45, 5, tzinfo=NEW_YORK)
TODAY = DIGEST_AT.date()
TODAY_TS = datetime(2026, 12, 15, 12, 0, tzinfo=NEW_YORK).timestamp()
YESTERDAY_TS = datetime(2026, 12, 14, 12, 0, tzinfo=NEW_YORK).timestamp()
DAY_DIR = Path("2026") / "12" / "2026-12-15"
PLANTED_SECRET = "PLANTED-paper-secret-7f3a9c"  # noqa: S105 - a planted test value, not a credential
PLANTED_ACCOUNT = "PLANTED-account-id-41d2e8"
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _load(name: str) -> ModuleType:
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import alphatrader_tick as tick
    import publish_ops_digest as digest
else:
    tick = _load("alphatrader_tick")  # loaded first: the digest imports it by name
    digest = _load("publish_ops_digest")


# --------------------------------------------------------------------------- #
# The operations root
# --------------------------------------------------------------------------- #


def _write_decision(root: Path, session: str) -> None:
    """Freeze one decision through `StrategyDecisionStore`."""
    from stock_screener.paper_runtime import (
        DecisionStatus,
        PersistedStrategyDecision,
        StrategyDecisionStore,
    )
    from stock_screener.portfolio_risk import SecurityIdentity
    from stock_screener.strategies import StrategyDecision, StrategySelection

    decision = StrategyDecision(
        strategy_id="ALPHATRADER",
        strategy_version="V1",
        strategy_fingerprint="s" * 64,
        decision_session=session,
        decision_at=f"{session}T21:00:00+00:00",
        first_execution_session="2026-12-16",
        input_fingerprint="i" * 64,
        universe_fingerprint="u" * 64,
        calendar_fingerprint="c" * 64,
        eligible_count=2,
        considered_count=2,
        target_count=2,
        selections=tuple(
            StrategySelection(
                identity=SecurityIdentity(kind="COMPANY", identity_id=index),
                final_score=90.0 - index,
                rank=index,
                desired_weight=0.5,
            )
            for index in (1, 2)
        ),
    )
    StrategyDecisionStore(root).record(
        PersistedStrategyDecision(
            decision=decision,
            status=DecisionStatus.DECIDED,
            runtime_id="alphatrader1",
            strategy_authorization_fingerprint="b" * 64,
            recorded_at=f"{session}T21:00:30+00:00",
        )
    )


def _write_order(root: Path, order_id: str, symbol: str, *, filled: str) -> None:
    """Create, submit, acknowledge and fill one order through `ExecutionStore`."""
    from stock_screener.execution import (
        AttributionShare,
        ExecutionEventType,
        ExecutionFill,
        ExecutionStore,
        Order,
        OrderAcknowledgedEvent,
        OrderCreatedEvent,
        OrderFilledEvent,
        OrderSide,
        OrderSubmittedEvent,
    )
    from stock_screener.portfolio_risk import SecurityIdentity

    store = ExecutionStore(root / "runtime" / "execution")
    journal = store.load_journal()
    moment = "2026-12-15T14:35:00+00:00"
    quantity = Decimal(10)
    plan = "plan-1"
    common: dict[str, Any] = {
        "order_id": order_id,
        "execution_plan_id": plan,
        "occurred_at": moment,
        "recorded_at": moment,
    }
    order = Order(
        order_id=order_id,
        execution_plan_id=plan,
        authorization_fingerprint="a" * 64,
        identity=SecurityIdentity(kind="COMPANY", identity_id=len(order_id)),
        side=OrderSide.BUY,
        quantity=quantity,
        sizing_price=Decimal(100),
        attribution=(AttributionShare(strategy_id="ALPHATRADER", quantity=quantity),),
        created_at=moment,
        symbol=symbol,
    )
    store.commit(
        journal,
        OrderCreatedEvent(
            event_id=f"CREATED:{order_id}",
            event_type=ExecutionEventType.ORDER_CREATED,
            order=order,
            **common,
        ),
    )
    for event_type, cls in (
        (ExecutionEventType.ORDER_SUBMITTED, OrderSubmittedEvent),
        (ExecutionEventType.ORDER_ACKNOWLEDGED, OrderAcknowledgedEvent),
    ):
        store.commit(
            journal,
            cls(
                event_id=f"{event_type}:{order_id}",
                event_type=event_type,
                venue="EXTERNAL_PAPER",
                **common,
            ),
        )
    fill = ExecutionFill(
        fill_id=f"EXT:{order_id}",
        order_id=order_id,
        identity=order.identity,
        side=OrderSide.BUY,
        quantity=quantity,
        price=Decimal(filled),
        effective_at=moment,
        attribution=(AttributionShare(strategy_id="ALPHATRADER", quantity=quantity),),
        source_fingerprint="f" * 64,
        venue="EXTERNAL_PAPER",
    )
    store.commit(
        journal,
        OrderFilledEvent(
            event_id=f"FILLED:{fill.fill_id}",
            event_type=ExecutionEventType.ORDER_FILLED,
            fill=fill,
            **common,
        ),
    )


def _write_reconciliation(root: Path, run_id: str, note: str = "") -> None:
    """Persist a reconciliation report in the shape the runtime writes it."""
    from stock_screener.paper_operations import atomic_write_verified

    atomic_write_verified(
        root / "runtime" / "reconciliations" / f"{run_id}.json",
        {
            "version": "OPERATIONAL_RECONCILIATION_RECORD_V1",
            "run_id": run_id,
            "evaluated_at": "2026-12-15T17:00:00+00:00",
            "result": {
                "verdict": "BREAKS_BLOCKING",
                "position_breaks": [{"identity": "COMPANY:1", "note": note}],
            },
        },
    )


def _files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file())


def _stamp(paths: Sequence[Path], when: float) -> None:
    for path in paths:
        os.utime(path, (when, when))


@dataclass
class Ops:
    """The populated operations root, and what was written on the digest's day."""

    root: Path

    def files(self) -> list[Path]:
        return _files(self.root)

    def tree_hashes(self) -> dict[str, str]:
        return {
            str(p.relative_to(self.root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in self.files()
        }


@pytest.fixture
def ops(paper_runtime: Any) -> Ops:
    """A bootstrapped root holding yesterday's records and today's."""
    root: Path = paper_runtime.root
    _write_decision(root, "2026-12-14")
    _write_order(root, "order-yesterday", "OLD", filled="90.00")
    _write_reconciliation(root, "opsrun-yesterday")
    before = set(_files(root))
    _stamp(sorted(before), YESTERDAY_TS)

    _write_decision(root, "2026-12-15")
    _write_order(root, "order-today", "AAA", filled="101.25")
    _write_reconciliation(root, "opsrun-today", note=f"{PLANTED_SECRET} {PLANTED_ACCOUNT}")
    audit = root / "request_audit" / "audit-today.json"
    audit.parent.mkdir(parents=True)
    audit.write_text('{"marker": "REQUEST-AUDIT-MARKER"}', encoding="utf-8")
    ledger = sorted((root / "runtime" / "portfolio" / "ledger").glob("*.json"))
    _stamp([*(set(_files(root)) - before), *ledger], TODAY_TS)
    return Ops(root)


# --------------------------------------------------------------------------- #
# The records repository
# --------------------------------------------------------------------------- #


def _git(*args: str) -> str:
    result = subprocess.run(  # noqa: S603 - fixed git argv in a temporary directory
        ["git", *args],  # noqa: S607 - git from PATH
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


@dataclass
class Records:
    """A clone of a bare repository, both in the test's temporary directory."""

    remote: Path
    clone: Path

    def remote_subjects(self) -> list[str]:
        out = _git("--git-dir", str(self.remote), "log", "--all", "--format=%s")
        return out.split("\n")[:-1] if out else []

    @property
    def day(self) -> Path:
        return self.clone / DAY_DIR

    def day_files(self) -> dict[str, bytes]:
        return {str(p.relative_to(self.day)): p.read_bytes() for p in _files(self.day)}


@pytest.fixture
def records(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Records:
    """An empty records repository, cloned, with git isolated from this machine."""
    empty = tmp_path / "gitconfig"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    remote = tmp_path / "records.git"
    clone = tmp_path / "records"
    _git("init", "--quiet", "--bare", "--initial-branch=main", str(remote))
    _git("clone", "--quiet", str(remote), str(clone))
    for key, value in (
        ("user.name", "Digest Test"),
        ("user.email", "digest@example.invalid"),
        ("commit.gpgsign", "false"),
    ):
        _git("-C", str(clone), "config", key, value)
    return Records(remote, clone)


# --------------------------------------------------------------------------- #
# The digest
# --------------------------------------------------------------------------- #


@dataclass
class Commands:
    """Scripted `paper-ops` commands: output lines and an exit code each."""

    scripts: dict[str, tuple[list[str], int]] = field(default_factory=dict)
    ran: list[tuple[str, ...]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], on_line: Callable[[str], None]) -> int:
        self.ran.append(tuple(argv))
        name = argv[5]
        lines, code = self.scripts.get(name, ([f"  {name}: fine"], 0))
        for line in lines:
            on_line(line)
        return code


@dataclass
class Alerts:
    """Records each alert the digest sends."""

    sent: list[tuple[tuple[str, ...], str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], message: str) -> str:
        self.sent.append((tuple(argv), message))
        return "alert sent"


@dataclass
class Harness:
    tmp: Path
    ops: Ops
    records: Records
    commands: Commands = field(default_factory=Commands)
    alerts: Alerts = field(default_factory=Alerts)
    sender: Callable[[Sequence[str], str], str] | None = None
    secrets: tuple[str, ...] | None = ()
    runner: Callable[[Sequence[str], Callable[[str], None]], int] | None = None
    slept: list[float] = field(default_factory=list)
    sleep: Callable[[float], None] | None = None
    clock: datetime = DIGEST_AT

    @property
    def paths(self) -> digest.DigestPaths:
        repo = self.tmp / "repo"
        repo.mkdir(exist_ok=True)
        return digest.DigestPaths(
            repo=repo,
            operations_root=self.ops.root,
            records=self.records.clone,
            config=self.tmp / "tick.toml",
            log_dir=self.tmp / "logs",
            lock=self.tmp / "logs" / "tick.lock",
            uv="uv",
        )

    def config(self, text: str) -> None:
        (self.tmp / "tick.toml").write_text(text, encoding="utf-8")

    def tick_log(self, text: str) -> None:
        path = self.tmp / "logs" / "tick-2026-12-15.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        if self.sleep is not None:
            self.sleep(seconds)

    def run(self) -> int:
        env = digest.DigestEnvironment(
            clock=lambda: self.clock,
            run_command=self.runner or self.commands,
            send_alert=self.sender or self.alerts,
            secrets=self.secrets,
            sleep=self._sleep,
            lock_wait=30.0,
            lock_poll=10.0,
        )
        code: int = digest.run_digest(self.paths, env)
        return code

    def json(self, name: str) -> Any:
        return json.loads((self.records.day / name).read_text(encoding="utf-8"))

    def digest_log(self) -> str:
        return (self.tmp / "logs" / "digest-2026-12-15.log").read_text(encoding="utf-8")


@pytest.fixture
def harness(tmp_path: Path, ops: Ops, records: Records) -> Harness:
    h = Harness(tmp_path, ops, records)
    h.tick_log("2026-12-15T12:00:05-05:00 tick start\n")
    return h


def _with_alerts(h: Harness) -> None:
    h.config('alert_command = ["/opt/notify", "--to", "owner"]\n')


def _cli(argv: Sequence[str], on_line: Callable[[str], None]) -> int:
    """Run `stock-screener <args>` in process, as `uv run` would out of process."""
    from typer.testing import CliRunner

    from stock_screener.cli import app

    assert list(argv[:4]) == ["uv", "run", "--frozen", "stock-screener"]
    result = CliRunner().invoke(app, list(argv[4:]))
    for line in ANSI.sub("", result.output).splitlines():
        on_line(line)
    return result.exit_code


# --------------------------------------------------------------------------- #
# AC1 — secrets
# --------------------------------------------------------------------------- #


def test_no_planted_secret_or_account_id_appears_anywhere_in_the_digest(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPACA_PAPER_SECRET_KEY", PLANTED_SECRET)
    monkeypatch.setenv("ALPACA_PAPER_ACCOUNT_ID", PLANTED_ACCOUNT)
    get_settings.cache_clear()
    harness.secrets = digest.digest_secrets()
    harness.tick_log(f"debug secret={PLANTED_SECRET} account={PLANTED_ACCOUNT}\n")
    harness.commands.scripts["status"] = ([f"  account : {PLANTED_ACCOUNT}"], 0)

    code = harness.run()

    written = b"".join(harness.records.day_files().values())
    assert code == digest.EXIT_OK
    assert PLANTED_SECRET.encode() not in written
    assert PLANTED_ACCOUNT.encode() not in written
    assert b"[REDACTED]" in harness.records.day_files()["tick.log"]
    assert b"[REDACTED]" in harness.records.day_files()["reconciliations/opsrun-today.json"]


def test_settings_that_did_not_load_publish_nothing(harness: Harness) -> None:
    _with_alerts(harness)
    harness.secrets = None

    code = harness.run()

    assert code == digest.EXIT_FAILED
    assert not harness.records.day.exists()
    assert harness.commands.ran == []
    assert harness.records.remote_subjects() == []
    assert len(harness.alerts.sent) == 1


# --------------------------------------------------------------------------- #
# AC2 — the operations root is only read
# --------------------------------------------------------------------------- #


def test_the_real_read_commands_and_exports_leave_the_operations_root_unchanged(
    harness: Harness,
) -> None:
    before = harness.ops.tree_hashes()
    harness.runner = _cli

    code = harness.run()

    assert harness.ops.tree_hashes() == before
    assert code == digest.EXIT_OK, harness.digest_log()
    status = (harness.records.day / "paper-ops-status.txt").read_text(encoding="utf-8")
    assert "exit 0" in status


# --------------------------------------------------------------------------- #
# AC3 — the tick's lock
# --------------------------------------------------------------------------- #


def _hold(path: Path) -> Any:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a")
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    return handle


def test_a_held_tick_lock_makes_the_digest_wait_and_then_give_up(harness: Harness) -> None:
    _with_alerts(harness)
    held = _hold(harness.paths.lock)
    try:
        code = harness.run()
    finally:
        held.close()

    assert code == digest.EXIT_BUSY
    assert sum(harness.slept) == 30.0
    assert harness.commands.ran == []
    assert not harness.records.day.exists()
    assert len(harness.alerts.sent) == 1


def test_a_tick_finishing_during_the_wait_lets_the_digest_run(harness: Harness) -> None:
    held = _hold(harness.paths.lock)
    harness.sleep = lambda _seconds: held.close()

    code = harness.run()

    assert code == digest.EXIT_OK
    assert harness.slept == [10.0]
    assert len(harness.commands.ran) == len(digest.READ_COMMANDS)


def test_the_digest_releases_the_lock(harness: Harness) -> None:
    harness.run()

    held = _hold(harness.paths.lock)
    held.close()


# --------------------------------------------------------------------------- #
# AC4 — only the day's records, never the request audit
# --------------------------------------------------------------------------- #


def test_only_the_days_decision_is_exported_with_its_targets(harness: Harness) -> None:
    harness.run()

    decisions = harness.json("decisions.json")
    assert [row["decision_session"] for row in decisions] == ["2026-12-15"]
    assert decisions[0]["selections"] == [
        {"identity": "COMPANY:1", "rank": 1, "target_weight": 0.5},
        {"identity": "COMPANY:2", "rank": 2, "target_weight": 0.5},
    ]


def test_only_the_days_orders_are_exported_with_their_fills(harness: Harness) -> None:
    harness.run()

    assert harness.json("executions.json") == [
        {
            "order_id": "order-today",
            "security": "COMPANY:11",
            "side": "BUY",
            "quantity": "10.00000000",
            "status": "FILLED",
            "filled_quantity": "10.00000000",
            "fill_price": "101.25000000",
            "reason": None,
        }
    ]


def test_only_the_days_reconciliation_is_copied_unchanged(harness: Harness) -> None:
    source = harness.ops.root / "runtime" / "reconciliations" / "opsrun-today.json"

    harness.run()

    copied = sorted(p.name for p in (harness.records.day / "reconciliations").iterdir())
    assert copied == ["opsrun-today.json"]
    assert json.loads(
        (harness.records.day / "reconciliations" / "opsrun-today.json").read_text("utf-8")
    ) == json.loads(source.read_text(encoding="utf-8"))


def test_the_days_ledger_records_are_exported(harness: Harness) -> None:
    harness.run()

    ledger = harness.json("portfolio.json")
    assert [row["event"]["event_type"] for row in ledger] == ["OPENING_BALANCE"]


def test_a_day_with_no_records_exports_empty_summaries(harness: Harness) -> None:
    _stamp(harness.ops.files(), YESTERDAY_TS)

    harness.run()

    assert harness.json("decisions.json") == []
    assert harness.json("executions.json") == []
    assert harness.json("portfolio.json") == []
    assert not (harness.records.day / "reconciliations").exists()


def test_the_request_audit_is_never_exported(harness: Harness) -> None:
    harness.run()

    written = harness.records.day_files()
    assert not any("request_audit" in name for name in written)
    assert b"REQUEST-AUDIT-MARKER" not in b"".join(written.values())
    assert b"request_audit" not in written["changed-files.txt"]


# --------------------------------------------------------------------------- #
# AC5 — commits
# --------------------------------------------------------------------------- #


def test_a_first_run_commits_the_day_and_pushes_it(harness: Harness) -> None:
    code = harness.run()

    assert code == digest.EXIT_OK
    assert harness.records.remote_subjects() == ["digest 2026-12-15"]


def test_a_second_run_with_nothing_new_makes_no_commit(harness: Harness) -> None:
    harness.run()

    code = harness.run()

    assert code == digest.EXIT_OK
    assert harness.records.remote_subjects() == ["digest 2026-12-15"]


def test_a_second_run_with_something_new_replaces_the_day_and_commits(harness: Harness) -> None:
    harness.run()
    stale = harness.records.day / "left-behind.txt"
    stale.write_text("from an earlier version of the digest", encoding="utf-8")
    _write_reconciliation(harness.ops.root, "opsrun-later")
    _stamp([harness.ops.root / "runtime" / "reconciliations" / "opsrun-later.json"], TODAY_TS)

    code = harness.run()

    assert code == digest.EXIT_OK
    assert harness.records.remote_subjects() == ["digest 2026-12-15", "digest 2026-12-15"]
    assert not stale.exists()
    assert (harness.records.day / "reconciliations" / "opsrun-later.json").is_file()


def test_a_push_that_failed_is_retried_by_the_next_run(harness: Harness) -> None:
    remote = str(harness.records.remote)
    _git("-C", str(harness.records.clone), "remote", "set-url", "origin", remote + "-missing")
    harness.run()
    _git("-C", str(harness.records.clone), "remote", "set-url", "origin", remote)

    code = harness.run()

    assert code == digest.EXIT_OK
    assert harness.records.remote_subjects() == ["digest 2026-12-15"]


# --------------------------------------------------------------------------- #
# AC6 — failures alert once
# --------------------------------------------------------------------------- #


def test_a_failed_command_alerts_once_and_still_publishes_its_output(harness: Harness) -> None:
    _with_alerts(harness)
    harness.commands.scripts["verify-journal"] = (["JOURNAL VERIFICATION FAILED: broken"], 1)

    code = harness.run()

    assert code == digest.EXIT_FAILED
    assert len(harness.alerts.sent) == 1
    argv, message = harness.alerts.sent[0]
    assert argv == ("/opt/notify", "--to", "owner")
    assert "\n" not in message
    assert "paper-ops verify-journal exited 1" in message
    transcript = (harness.records.day / "paper-ops-verify-journal.txt").read_text("utf-8")
    assert "JOURNAL VERIFICATION FAILED" in transcript
    assert harness.records.remote_subjects() == ["digest 2026-12-15"]


def test_a_failed_export_alerts_once(harness: Harness) -> None:
    _with_alerts(harness)
    journal = sorted((harness.ops.root / "runtime" / "execution" / "journal").glob("*.json"))
    journal[-1].write_text("{ not json", encoding="utf-8")
    _stamp(journal[-1:], TODAY_TS)

    code = harness.run()

    assert code == digest.EXIT_FAILED
    assert len(harness.alerts.sent) == 1
    assert "export of executions.json failed" in harness.alerts.sent[0][1]
    assert "executions.json" in (harness.records.day / "FAILURES.txt").read_text("utf-8")


def test_a_failed_push_alerts_once(harness: Harness) -> None:
    _with_alerts(harness)
    remote = str(harness.records.remote) + "-missing"
    _git("-C", str(harness.records.clone), "remote", "set-url", "origin", remote)

    code = harness.run()

    assert code == digest.EXIT_FAILED
    assert len(harness.alerts.sent) == 1
    assert "git push exited" in harness.alerts.sent[0][1]


def test_the_alert_command_gets_the_message_as_one_argument_with_no_shell(
    harness: Harness,
) -> None:
    received = harness.tmp / "received.json"
    notifier = harness.tmp / "notify.py"
    notifier.write_text(
        f"import json, sys\nopen({str(received)!r}, 'w').write(json.dumps(sys.argv[1:]))\n",
        encoding="utf-8",
    )
    harness.config(f"alert_command = [{sys.executable!r}, {str(notifier)!r}]\n")
    harness.sender = tick.send_alert_command  # the real sender
    harness.commands.scripts["status"] = (["$(touch pwned)"], 1)

    code = harness.run()

    assert code == digest.EXIT_FAILED
    arguments = json.loads(received.read_text(encoding="utf-8"))
    assert len(arguments) == 1
    assert arguments[0].startswith("AlphaTrader digest 2026-12-15: FAILED:")
    assert not (harness.tmp / "repo" / "pwned").exists()


def test_without_an_alert_command_a_failure_is_only_logged(harness: Harness) -> None:
    harness.commands.scripts["status"] = ([], 2)

    code = harness.run()

    assert code == digest.EXIT_FAILED
    assert harness.alerts.sent == []
    assert "alert (no alert_command configured)" in harness.digest_log()


def test_a_missing_tick_log_is_a_reported_failure(harness: Harness) -> None:
    _with_alerts(harness)
    (harness.tmp / "logs" / "tick-2026-12-15.log").unlink()

    code = harness.run()

    assert code == digest.EXIT_FAILED
    assert "no tick log for 2026-12-15" in harness.alerts.sent[0][1]


def test_a_records_clone_inside_the_repository_is_refused(harness: Harness) -> None:
    _with_alerts(harness)
    inside = harness.paths.repo / "records"
    _git("clone", "--quiet", str(harness.records.remote), str(inside))
    harness.records = Records(harness.records.remote, inside)

    code = harness.run()

    assert code == digest.EXIT_FAILED
    assert harness.commands.ran == []
    assert "must be a separate clone" in harness.alerts.sent[0][1]


# --------------------------------------------------------------------------- #
# AC7 — checksums
# --------------------------------------------------------------------------- #


def test_sha256sums_matches_every_file_written(harness: Harness) -> None:
    harness.run()

    files = harness.records.day_files()
    listed = {
        name: digest_hex
        for digest_hex, name in (
            line.split("  ", 1) for line in files.pop("SHA256SUMS").decode().splitlines()
        )
    }
    assert listed == {name: hashlib.sha256(body).hexdigest() for name, body in files.items()}


# --------------------------------------------------------------------------- #
# AC8 — the systemd units
# --------------------------------------------------------------------------- #


def _unit(name: str) -> Any:
    import configparser

    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str  # type: ignore[assignment,method-assign] # systemd keys are case-sensitive
    parser.read_string((UNITS / name).read_text(encoding="utf-8"), source=name)
    return parser


def test_the_digest_timer_fires_after_the_last_slot_in_new_york_time() -> None:
    timer = _unit("alphatrader-digest.timer")["Timer"]

    assert timer["OnCalendar"] == "Mon..Fri *-*-* 16:45:00 America/New_York"
    assert timer["Unit"] == "alphatrader-digest.service"


def test_the_digest_service_is_an_unprivileged_oneshot_running_the_script() -> None:
    service = _unit("alphatrader-digest.service")["Service"]

    assert service["Type"] == "oneshot"
    assert service["User"] == "@USER@"
    assert service["ExecStart"].startswith("@UV@ run --frozen python scripts/publish_ops_digest.py")
    assert "--records @RECORDS@" in service["ExecStart"]


def test_a_digest_missed_while_the_machine_was_off_never_fires_late() -> None:
    timer = _unit("alphatrader-digest.timer")["Timer"]

    assert timer["Persistent"] == "false"


@pytest.mark.parametrize("name", ["alphatrader-digest.service", "alphatrader-digest.timer"])
def test_no_path_from_a_real_machine_appears_in_the_digest_units(name: str) -> None:
    text = (UNITS / name).read_text(encoding="utf-8")

    assert not re.search(r"/(Users|home|root)/", text)


# --------------------------------------------------------------------------- #
# AC9 — the how-to page
# --------------------------------------------------------------------------- #


def test_the_how_to_page_is_in_the_navigation() -> None:
    page = DOCS / "how-to" / "publish-the-daily-digest.md"

    assert page.is_file()
    assert "how-to/publish-the-daily-digest.md" in MKDOCS.read_text(encoding="utf-8")
