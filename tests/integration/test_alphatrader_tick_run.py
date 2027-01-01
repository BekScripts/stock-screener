"""One scheduler tick end to end: lock, clock check, commands, logs and alerts.

The commands and the alert sender are fakes at the tick's own boundary, except
where the point of the test is the real subprocess call (no shell) or the real
settings (secret redaction). Nothing here calls `timedatectl`, `uv` or
`stock-screener`.
"""

from __future__ import annotations

import fcntl
import importlib.util
import json
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import pytest

from stock_screener.paper_runtime.operational_calendar import operational_calendar

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence
    from types import ModuleType

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "alphatrader_tick.py"
NEW_YORK = ZoneInfo("America/New_York")
ORDINARY_NOON = datetime(2026, 12, 15, 12, 0, 5, tzinfo=NEW_YORK)
MONTH_END_CLOSE = datetime(2026, 12, 31, 16, 0, 5, tzinfo=NEW_YORK)
MONTH_END_PRE_OPEN = datetime(2026, 12, 31, 8, 30, 1, tzinfo=NEW_YORK)
EXECUTION_OPEN = datetime(2027, 1, 4, 9, 35, 5, tzinfo=NEW_YORK)
OBSERVED = "  slot        : SESSION_OBSERVATION for 2026-12-15"
DECIDED = "  slot        : STRATEGY_DECISION for 2026-12-31"


def _load() -> ModuleType:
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
    tick = _load()


@dataclass
class Clock:
    """A clock a fake command can move forward."""

    now: datetime

    def __call__(self) -> datetime:
        return self.now


@dataclass
class Commands:
    """Scripted `stock-screener` commands: output lines and an exit code each."""

    clock: Clock
    scripts: dict[str, tuple[list[str], int]] = field(default_factory=dict)
    advance: dict[str, timedelta] = field(default_factory=dict)
    ran: list[tuple[str, ...]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], on_line: Callable[[str], None]) -> int:
        self.ran.append(tuple(argv))
        name = argv[4]
        lines, code = self.scripts.get(name, ([], 0))
        for line in lines:
            on_line(line)
        self.clock.now += self.advance.get(name, timedelta(0))
        return code

    @property
    def names(self) -> list[str]:
        return [argv[4] if argv[4] != "paper-ops" else argv[5] for argv in self.ran]


@dataclass
class Alerts:
    """Records each alert the tick sends."""

    sent: list[tuple[tuple[str, ...], str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], message: str) -> str:
        self.sent.append((tuple(argv), message))
        return "alert sent"


@dataclass
class Harness:
    tmp: Path
    clock: Clock
    commands: Commands
    alerts: Alerts
    synchronised: bool = True
    secrets: tuple[str, ...] | None = ()
    runner: Callable[[Sequence[str], Callable[[str], None]], int] | None = None
    tick_clock: Callable[[], datetime] | None = None

    @property
    def paths(self) -> tick.TickPaths:
        return tick.TickPaths(
            config=self.tmp / "tick.toml",
            log_dir=self.tmp / "logs",
            lock=self.tmp / "logs" / "tick.lock",
            uv="uv",
        )

    def config(self, text: str) -> None:
        (self.tmp / "tick.toml").write_text(text, encoding="utf-8")

    def run(self) -> int:
        env = tick.TickEnvironment(
            clock=self.tick_clock or self.clock,
            clock_synchronised=lambda: self.synchronised,
            run_command=self.runner or self.commands,
            send_alert=self.alerts,
            calendar=operational_calendar(),
            secrets=self.secrets,
        )
        code: int = tick.run_tick(self.paths, env)
        return code

    def log_text(self) -> str:
        return "".join(p.read_text(encoding="utf-8") for p in (self.tmp / "logs").glob("*.log"))


@pytest.fixture
def harness(tmp_path: Path) -> Iterator[Harness]:
    clock = Clock(ORDINARY_NOON)
    yield Harness(tmp_path, clock, Commands(clock), Alerts())


def _with_alerts(h: Harness) -> None:
    h.config('alert_command = ["/opt/notify", "--to", "owner"]\n')


@pytest.mark.integration
def test_ordinary_noon_runs_run_due_once_and_succeeds_without_an_alert(harness: Harness) -> None:
    _with_alerts(harness)
    harness.commands.scripts["paper-ops"] = ([OBSERVED, "  status      : COMPLETED"], 0)

    code = harness.run()

    assert (code, harness.commands.names, harness.alerts.sent) == (0, ["run-due"], [])


@pytest.mark.integration
def test_run_due_is_run_through_uv_from_the_project_in_the_configured_mode(
    harness: Harness,
) -> None:
    harness.config('mode = "EXTERNAL_PAPER"\n')
    harness.commands.scripts["paper-ops"] = ([OBSERVED], 0)

    harness.run()

    assert harness.commands.ran == [
        (
            "uv",
            "run",
            "--frozen",
            "stock-screener",
            "paper-ops",
            "run-due",
            "--mode",
            "EXTERNAL_PAPER",
        )
    ]


@pytest.mark.integration
def test_absent_config_runs_run_due_in_observe_only(harness: Harness) -> None:
    harness.commands.scripts["paper-ops"] = ([OBSERVED], 0)

    harness.run()

    assert harness.commands.ran[0][-2:] == ("--mode", "OBSERVE_ONLY")


@pytest.mark.integration
def test_a_refused_mode_runs_nothing_and_still_alerts(harness: Harness) -> None:
    harness.config('mode = "LIVE"\nalert_command = ["/opt/notify"]\n')

    code = harness.run()

    assert (code, harness.commands.ran, len(harness.alerts.sent)) == (1, [], 1)


@pytest.mark.integration
def test_a_second_concurrent_tick_exits_without_running_anything(harness: Harness) -> None:
    lock = harness.tmp / "logs" / "tick.lock"
    lock.parent.mkdir(parents=True)
    with lock.open("a") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

        code = harness.run()

    assert (code, harness.commands.ran) == (tick.EXIT_BUSY, [])


@pytest.mark.integration
def test_the_lock_is_released_after_a_tick(harness: Harness) -> None:
    harness.commands.scripts["paper-ops"] = ([OBSERVED], 0)
    harness.run()

    second = harness.run()

    assert (second, len(harness.commands.ran)) == (0, 2)


@pytest.mark.integration
def test_an_unsynchronised_clock_runs_nothing_and_exits_non_zero(harness: Harness) -> None:
    harness.synchronised = False

    code = harness.run()

    assert (code, harness.commands.ran) == (1, [])
    assert "not NTP-synchronised" in harness.log_text()


@pytest.mark.integration
def test_the_month_end_decision_slot_runs_run_due_alone(harness: Harness) -> None:
    harness.clock.now = MONTH_END_CLOSE
    harness.commands.scripts["paper-ops"] = ([DECIDED], 0)

    code = harness.run()

    assert (code, harness.commands.names) == (0, ["run-due"])


@pytest.mark.integration
def test_month_end_scores_before_the_open_from_stored_fundamentals_and_completed_bars(
    harness: Harness,
) -> None:
    # P2-T9: the refresh runs nightly. P2-T11: scored pre-open, on bars dated
    # before the score date only.
    _with_alerts(harness)
    harness.clock.now = MONTH_END_PRE_OPEN

    code = harness.run()

    assert (code, harness.alerts.sent) == (0, [])
    assert harness.commands.ran == [
        (
            "uv",
            "run",
            "--frozen",
            "stock-screener",
            "run-daily",
            "--skip-fundamentals",
            "--bars-before-score-date",
        )
    ]
    assert "PRE_DECISION_SCORE step for 2026-12-31" in harness.log_text()


@pytest.mark.integration
def test_a_failing_run_daily_before_the_open_alerts_once(harness: Harness) -> None:
    _with_alerts(harness)
    harness.clock.now = MONTH_END_PRE_OPEN
    harness.commands.scripts["run-daily"] = (["Traceback (most recent call last):"], 1)

    harness.run()

    assert len(harness.alerts.sent) == 1
    assert (
        "FAILED: run-daily exited 1 on the PRE_DECISION_SCORE step for 2026-12-31"
        in harness.alerts.sent[0][1]
    )


@pytest.mark.integration
def test_a_failing_run_daily_before_the_open_runs_nothing_else(harness: Harness) -> None:
    harness.clock.now = MONTH_END_PRE_OPEN
    harness.commands.scripts["run-daily"] = (["Traceback (most recent call last):"], 1)

    code = harness.run()

    assert (code, harness.commands.names) == (1, ["run-daily"])


@pytest.mark.integration
def test_a_held_lock_before_the_open_scores_nothing_and_exits_busy(harness: Harness) -> None:
    _with_alerts(harness)
    harness.clock.now = MONTH_END_PRE_OPEN
    lock = harness.tmp / "logs" / "tick.lock"
    lock.parent.mkdir(parents=True)
    with lock.open("a") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

        code = harness.run()

    assert (code, harness.commands.ran, len(harness.alerts.sent)) == (tick.EXIT_BUSY, [], 1)


@pytest.mark.integration
def test_an_unsynchronised_clock_scores_nothing_before_the_open(harness: Harness) -> None:
    harness.clock.now = MONTH_END_PRE_OPEN
    harness.synchronised = False

    code = harness.run()

    assert (code, harness.commands.ran) == (1, [])


@pytest.mark.integration
@pytest.mark.parametrize(
    ("planned", "started"),
    [
        (MONTH_END_CLOSE, MONTH_END_CLOSE + timedelta(minutes=31)),
        (EXECUTION_OPEN, EXECUTION_OPEN + timedelta(minutes=26)),
        (ORDINARY_NOON, ORDINARY_NOON + timedelta(minutes=121)),
    ],
    ids=["decision", "execution", "observation"],
)
def test_a_window_that_closes_after_planning_runs_nothing_and_alerts_once(
    harness: Harness, planned: datetime, started: datetime
) -> None:
    # The clock jumps once the open slot is in the log: after the plan is made
    # and before the command would start, as on a machine that slept in between.
    _with_alerts(harness)
    harness.tick_clock = lambda: started if "is open until" in harness.log_text() else planned

    code = harness.run()

    assert (code, harness.commands.ran, len(harness.alerts.sent)) == (1, [], 1)
    assert "closed before run-due could start; nothing is run late" in harness.alerts.sent[0][1]


@pytest.mark.integration
def test_a_failure_calls_the_alert_command_once_with_the_message_as_one_argument(
    harness: Harness,
) -> None:
    _with_alerts(harness)
    harness.commands.scripts["paper-ops"] = (["Traceback (most recent call last):"], 1)

    code = harness.run()

    assert code == 1
    assert len(harness.alerts.sent) == 1
    argv, message = harness.alerts.sent[0]
    assert argv == ("/opt/notify", "--to", "owner")
    assert message.startswith("AlphaTrader tick 2026-12-15 12:00 ET: FAILED: run-due exited 1")
    assert "\n" not in message


@pytest.mark.integration
def test_a_block_calls_the_alert_command_once_naming_its_code(harness: Harness) -> None:
    _with_alerts(harness)
    harness.commands.scripts["paper-ops"] = (
        ["BLOCKED: RUNTIME_NOT_ARMED: the runtime holds no arm for OBSERVE_ONLY"],
        1,
    )

    code = harness.run()

    assert (code, len(harness.alerts.sent)) == (tick.EXIT_BLOCKED, 1)
    assert "BLOCKED RUNTIME_NOT_ARMED" in harness.alerts.sent[0][1]


@pytest.mark.integration
@pytest.mark.parametrize("status", ["BLOCKED", "KILLED", "PAUSED", "MISSED"])
def test_a_run_that_did_not_complete_alerts_once_naming_its_status(
    harness: Harness, status: str
) -> None:
    # P1-T16: `run-due` reports a run that ended without completing as
    # `BLOCKED: <status>: <reason>` after its summary, and exits 1.
    _with_alerts(harness)
    harness.commands.scripts["paper-ops"] = (
        [OBSERVED, f"  status      : {status}", f"BLOCKED: {status}: {status}: OPERATOR_KILL"],
        1,
    )

    code = harness.run()

    assert (code, len(harness.alerts.sent), harness.commands.names) == (
        tick.EXIT_BLOCKED,
        1,
        ["run-due"],
    )
    assert (
        f"BLOCKED: run-due BLOCKED {status} on the SESSION_OBSERVATION slot"
        in (harness.alerts.sent[0][1])
    )


@pytest.mark.integration
def test_a_block_is_never_retried_in_the_same_tick(harness: Harness) -> None:
    harness.commands.scripts["paper-ops"] = (["BLOCKED: STRATEGY_REFUSED: no scores"], 1)

    harness.run()

    assert harness.commands.names == ["run-due"]


@pytest.mark.integration
def test_a_stopped_line_without_a_code_is_a_block_named_uncoded(harness: Harness) -> None:
    _with_alerts(harness)
    harness.commands.scripts["paper-ops"] = (["STOPPED: 'X' is not an operations mode"], 1)

    code = harness.run()

    assert (code, "STOPPED UNCODED" in harness.alerts.sent[0][1]) == (tick.EXIT_BLOCKED, True)


@pytest.mark.integration
def test_run_due_exiting_one_without_a_refusal_line_is_a_failure_not_a_block(
    harness: Harness,
) -> None:
    harness.commands.scripts["paper-ops"] = (["something unexpected"], 1)

    code = harness.run()

    assert code == tick.EXIT_FAILED


@pytest.mark.integration
def test_run_due_running_no_slot_where_the_tick_expected_one_is_a_failure(
    harness: Harness,
) -> None:
    _with_alerts(harness)
    harness.commands.scripts["paper-ops"] = (
        ["  no operational slot is due at 2026-12-15T17:00:05+00:00"],
        0,
    )

    code = harness.run()

    assert (code, len(harness.alerts.sent)) == (1, 1)
    assert "ran no such slot" in harness.alerts.sent[0][1]


@pytest.mark.integration
def test_without_an_alert_command_a_failure_is_only_logged(harness: Harness) -> None:
    harness.commands.scripts["paper-ops"] = (["boom"], 2)

    code = harness.run()

    assert (code, harness.alerts.sent) == (1, [])
    assert "alert (no alert_command configured): AlphaTrader tick" in harness.log_text()


@pytest.mark.integration
def test_nothing_due_runs_nothing_and_does_not_alert(harness: Harness) -> None:
    _with_alerts(harness)
    harness.clock.now = datetime(2026, 12, 25, 12, 0, tzinfo=NEW_YORK)

    code = harness.run()

    assert (code, harness.commands.ran, harness.alerts.sent) == (0, [], [])


@pytest.mark.integration
def test_a_calendar_that_has_run_out_fails_and_alerts(harness: Harness) -> None:
    _with_alerts(harness)
    harness.clock.now = datetime(2028, 4, 3, 12, 0, tzinfo=NEW_YORK)

    code = harness.run()

    assert (code, harness.commands.ran, len(harness.alerts.sent)) == (1, [], 1)
    assert "CALENDAR_EXHAUSTED" in harness.alerts.sent[0][1]


@pytest.mark.integration
def test_an_unexpected_error_is_a_logged_and_alerted_failure(harness: Harness) -> None:
    _with_alerts(harness)

    def explode(argv: Sequence[str], on_line: Callable[[str], None]) -> int:
        raise OSError("disk full")

    harness.runner = explode

    code = harness.run()

    assert (code, len(harness.alerts.sent)) == (1, 1)
    assert "the tick raised OSError: disk full" in harness.alerts.sent[0][1]


@pytest.mark.integration
def test_settings_that_did_not_load_run_nothing(harness: Harness) -> None:
    harness.secrets = None

    code = harness.run()

    assert (code, harness.commands.ran) == (1, [])


@pytest.mark.integration
def test_each_day_gets_its_own_log_file_dated_in_new_york(harness: Harness) -> None:
    harness.clock.now = datetime(2026, 12, 15, 21, 0, tzinfo=NEW_YORK)  # 02:00 UTC next day

    harness.run()

    assert [p.name for p in (harness.tmp / "logs").glob("*.log")] == ["tick-2026-12-15.log"]


@pytest.mark.integration
def test_no_settings_secret_reaches_the_log_or_the_alert(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    planted = "PLANTED-paper-secret-7f3a9c"
    monkeypatch.setenv("ALPACA_PAPER_SECRET_KEY", planted)
    harness.secrets = tick.settings_secrets()
    _with_alerts(harness)
    harness.commands.scripts["paper-ops"] = (
        [f"debug secret={planted}", f"BLOCKED: VENUE_REFUSED: key {planted} was refused"],
        1,
    )

    harness.run()

    assert planted not in harness.log_text()
    assert planted not in harness.alerts.sent[0][1]
    assert planted not in capsys.readouterr().out
    assert "[REDACTED]" in harness.log_text()


@pytest.mark.integration
def test_the_alert_command_gets_the_message_as_one_argument_with_no_shell(
    tmp_path: Path,
) -> None:
    received = tmp_path / "received.json"
    notifier = tmp_path / "notify.py"
    notifier.write_text(
        f"import json, sys\nopen({str(received)!r}, 'w').write(json.dumps(sys.argv[1:]))\n",
        encoding="utf-8",
    )
    message = "FAILED: $(touch pwned); echo `id` > also-pwned | cat 'quoted' \"double\""

    result = tick.send_alert_command([sys.executable, str(notifier)], message)

    assert result == "alert sent"
    assert json.loads(received.read_text(encoding="utf-8")) == [message]
    assert not (tmp_path / "pwned").exists()
    assert not (tmp_path / "also-pwned").exists()


@pytest.mark.integration
def test_an_alert_command_that_cannot_start_is_reported_not_raised(tmp_path: Path) -> None:
    result = tick.send_alert_command([str(tmp_path / "missing")], "message")

    assert result.startswith("alert command could not start")


@pytest.mark.integration
def test_a_failing_alert_command_is_reported(tmp_path: Path) -> None:
    result = tick.send_alert_command([sys.executable, "-c", "raise SystemExit(4)"], "message")

    assert result == "alert command exited 4"


@pytest.mark.integration
def test_run_streaming_passes_every_line_and_the_exit_code(tmp_path: Path) -> None:
    lines: list[str] = []
    program = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"

    code = tick.run_streaming([sys.executable, "-c", program], lines.append, tmp_path)

    assert (code, sorted(lines)) == (3, ["err", "out"])


@pytest.mark.integration
def test_run_streaming_reports_a_command_that_cannot_start(tmp_path: Path) -> None:
    lines: list[str] = []

    code = tick.run_streaming([str(tmp_path / "missing")], lines.append, tmp_path)

    assert code == 127


@pytest.mark.integration
def test_without_timedatectl_the_clock_counts_as_unsynchronised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)

    assert tick.ntp_synchronised() is False


def _would_run(tmp_path: Path, capsys: pytest.CaptureFixture[str], at: str) -> list[str]:
    """The commands a dry run at an instant prints."""
    code = tick.main(["--dry-run", "--config", str(tmp_path / "none.toml"), "--at", at])

    assert code == 0
    return [line.strip() for line in capsys.readouterr().out.splitlines() if "would run:" in line]


@pytest.mark.integration
def test_dry_run_at_the_month_end_close_prints_run_due_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shown = _would_run(tmp_path, capsys, "2026-12-31T16:00:05-05:00")

    assert shown == ["would run: stock-screener paper-ops run-due --mode OBSERVE_ONLY"]


@pytest.mark.integration
def test_dry_run_before_the_month_end_open_prints_the_scoring_step(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shown = _would_run(tmp_path, capsys, "2026-12-31T08:30:00-05:00")

    assert shown == [
        "would run: stock-screener run-daily --skip-fundamentals --bars-before-score-date"
    ]


@pytest.mark.integration
def test_at_without_dry_run_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    code = tick.main(["--at", "2026-12-31T16:00:05-05:00"])

    assert code == 1
    assert "only allowed with --dry-run" in capsys.readouterr().out
