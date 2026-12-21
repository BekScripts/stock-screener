"""P2-T9 — fundamentals are refreshed nightly, outside every slot.

The refresh's command and alert are fakes at the script's own boundary, except
where the point of the test is the real thing: the real alert sender (no
shell), and the whole script run as a process and stopped with SIGTERM, as
systemd's time limit stops it. Nothing here runs `uv` or `stock-screener`.

`run-daily --skip-fundamentals` is tested with the other `run-daily` tests in
`test_cli_scoring.py`, and the tick's decision plan in the tick's own tests.
"""

from __future__ import annotations

import configparser
import fcntl
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from types import ModuleType

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
UNITS = SCRIPTS / "systemd"
DOCS = ROOT / "docs"
NEW_YORK = ZoneInfo("America/New_York")
NIGHT = datetime(2026, 12, 22, 2, 15, 3, tzinfo=NEW_YORK)
SUMMARY = "fundamentals: processed=5938 succeeded=52 skipped=5834 failed=52 rows=1040"
TICK_PLACEHOLDERS = {"@USER@", "@REPO@", "@UV@", "@CONFIG@", "@LOG_DIR@"}
ON_CALENDAR = re.compile(r"^Mon\.\.Fri \*-\*-\* (\d\d):(\d\d):00 America/New_York$")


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
    import refresh_fundamentals as refresh
else:
    tick = _load("alphatrader_tick")  # loaded first: the refresh imports it by name
    refresh = _load("refresh_fundamentals")


# --------------------------------------------------------------------------- #
# The harness
# --------------------------------------------------------------------------- #


@dataclass
class Clock:
    """A clock the fake command can move forward."""

    now: datetime

    def __call__(self) -> datetime:
        return self.now


@dataclass
class Command:
    """A scripted `update-fundamentals`: its output, exit code and duration."""

    clock: Clock
    lines: list[str] = field(default_factory=lambda: [SUMMARY])
    code: int = 0
    takes: timedelta = timedelta(minutes=47, seconds=16)
    raises: Exception | None = None
    ran: list[tuple[str, ...]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], on_line: Callable[[str], None]) -> int:
        self.ran.append(tuple(argv))
        if self.raises is not None:
            raise self.raises
        for line in self.lines:
            on_line(line)
        self.clock.now += self.takes
        return self.code


@dataclass
class Alerts:
    """Records each alert sent."""

    sent: list[tuple[tuple[str, ...], str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], message: str) -> str:
        self.sent.append((tuple(argv), message))
        return "alert sent"


@dataclass
class Harness:
    tmp: Path
    clock: Clock
    command: Command
    alerts: Alerts
    secrets: tuple[str, ...] | None = ()
    stopped: bool = False
    sender: Callable[[Sequence[str], str], str] | None = None

    @property
    def paths(self) -> refresh.RefreshPaths:
        return refresh.RefreshPaths(
            config=self.tmp / "tick.toml", log_dir=self.tmp / "logs", uv="uv"
        )

    def config(self, text: str) -> None:
        (self.tmp / "tick.toml").write_text(text, encoding="utf-8")

    def run(self) -> int:
        env = refresh.RefreshEnvironment(
            clock=self.clock,
            run_command=self.command,
            send_alert=self.sender or self.alerts,
            secrets=self.secrets,
            stop_requested=lambda: self.stopped,
        )
        code: int = refresh.run_refresh(self.paths, env)
        return code

    def log(self) -> str:
        return (self.tmp / "logs" / "fundamentals-2026-12-22.log").read_text(encoding="utf-8")


@pytest.fixture
def harness(tmp_path: Path) -> Harness:
    clock = Clock(NIGHT)
    return Harness(tmp_path, clock, Command(clock), Alerts())


def _with_alerts(harness: Harness) -> None:
    harness.config('alert_command = ["/opt/notify", "--to", "owner"]\n')


# --------------------------------------------------------------------------- #
# AC4 — the refresh script
# --------------------------------------------------------------------------- #


def test_the_refresh_runs_update_fundamentals_once_through_uv(harness: Harness) -> None:
    _with_alerts(harness)

    code = harness.run()

    assert (code, harness.alerts.sent) == (refresh.EXIT_OK, [])
    assert harness.command.ran == [
        ("uv", "run", "--frozen", "stock-screener", "update-fundamentals")
    ]


def test_the_refresh_writes_a_dated_log_beside_the_ticks(harness: Harness) -> None:
    harness.run()

    assert [p.name for p in (harness.tmp / "logs").iterdir()] == ["fundamentals-2026-12-22.log"]


def test_the_log_holds_the_stages_summary_and_how_long_it_took(harness: Harness) -> None:
    harness.run()

    log = harness.log()
    assert f"summary: {SUMMARY}" in log
    assert "exit 0: stock-screener update-fundamentals after 0:47:16" in log


def test_a_held_tick_lock_does_not_delay_the_refresh(harness: Harness) -> None:
    lock = harness.tmp / "logs" / "tick.lock"
    lock.parent.mkdir(parents=True)
    with lock.open("a") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        began = time.monotonic()

        code = harness.run()

        waited = time.monotonic() - began
    assert (code, len(harness.command.ran)) == (refresh.EXIT_OK, 1)
    assert waited < 5


def test_a_failed_command_alerts_once_and_exits_non_zero(harness: Harness) -> None:
    _with_alerts(harness)
    harness.command.code = 1

    code = harness.run()

    assert code == refresh.EXIT_FAILED
    assert len(harness.alerts.sent) == 1
    argv, message = harness.alerts.sent[0]
    assert argv == ("/opt/notify", "--to", "owner")
    assert message == (
        "AlphaTrader fundamentals 2026-12-22: FAILED: update-fundamentals exited 1 after 0:47:16"
    )


def test_an_exception_alerts_once_and_exits_non_zero(harness: Harness) -> None:
    _with_alerts(harness)
    harness.command.raises = RuntimeError("disk full")

    code = harness.run()

    assert code == refresh.EXIT_FAILED
    assert [message for _, message in harness.alerts.sent] == [
        "AlphaTrader fundamentals 2026-12-22: FAILED: the refresh raised RuntimeError: disk full"
    ]


def test_a_stop_counts_as_a_failure_even_when_the_command_exits_zero(harness: Harness) -> None:
    _with_alerts(harness)
    harness.stopped = True

    code = harness.run()

    assert code == refresh.EXIT_FAILED
    assert len(harness.alerts.sent) == 1
    assert "update-fundamentals was stopped after 0:47:16" in harness.alerts.sent[0][1]


def test_settings_that_did_not_load_run_nothing_and_alert(harness: Harness) -> None:
    _with_alerts(harness)
    harness.secrets = None

    code = harness.run()

    assert (code, harness.command.ran, len(harness.alerts.sent)) == (refresh.EXIT_FAILED, [], 1)


def test_without_an_alert_command_a_failure_is_only_logged(harness: Harness) -> None:
    harness.command.code = 2

    code = harness.run()

    assert (code, harness.alerts.sent) == (refresh.EXIT_FAILED, [])
    assert "alert (no alert_command configured)" in harness.log()


def test_a_secret_in_the_commands_output_is_kept_out_of_the_log_and_the_alert(
    harness: Harness,
) -> None:
    _with_alerts(harness)
    harness.secrets = ("PLANTED-secret-91be",)
    harness.command.lines = ["fetch failed with PLANTED-secret-91be"]
    harness.command.raises = RuntimeError("PLANTED-secret-91be")

    harness.run()

    assert "PLANTED-secret-91be" not in harness.log()
    assert "PLANTED-secret-91be" not in harness.alerts.sent[0][1]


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
    harness.command.raises = RuntimeError("$(touch pwned)")

    code = harness.run()

    assert code == refresh.EXIT_FAILED
    arguments = json.loads(received.read_text(encoding="utf-8"))
    assert len(arguments) == 1
    assert arguments[0].startswith("AlphaTrader fundamentals 2026-12-22: FAILED:")
    assert not (harness.tmp / "pwned").exists()


def _wait_for(path: Path, seconds: float = 30.0) -> None:
    deadline = time.monotonic() + seconds
    while not path.exists():
        if time.monotonic() > deadline:
            raise AssertionError(f"{path} never appeared")
        time.sleep(0.05)


def test_a_sigterm_stops_the_command_alerts_once_and_exits_non_zero(tmp_path: Path) -> None:
    # What systemd does at RuntimeMaxSec=: the whole script, run as a process,
    # with a stand-in for `uv` that would otherwise run for a minute.
    pid_file = tmp_path / "child.pid"
    fake_uv = tmp_path / "uv"
    fake_uv.write_text(
        f"#!{sys.executable}\n"
        "import os, sys, time\n"
        f"open({str(pid_file)!r}, 'w').write(str(os.getpid()))\n"
        "print('fetching', flush=True)\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    fake_uv.chmod(0o755)
    alerts = tmp_path / "alerts.txt"
    notifier = tmp_path / "notify.py"
    notifier.write_text(
        f"import sys\nopen({str(alerts)!r}, 'a').write(sys.argv[1] + '\\n')\n", encoding="utf-8"
    )
    config = tmp_path / "tick.toml"
    config.write_text(f"alert_command = [{sys.executable!r}, {str(notifier)!r}]\n", "utf-8")
    process = subprocess.Popen(  # noqa: S603 - a fixed argv built here
        [
            sys.executable,
            str(SCRIPTS / "refresh_fundamentals.py"),
            "--repo",
            str(tmp_path),
            "--uv",
            str(fake_uv),
            "--config",
            str(config),
            "--log-dir",
            str(tmp_path / "logs"),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    _wait_for(pid_file)
    child = int(pid_file.read_text(encoding="utf-8"))

    process.send_signal(signal.SIGTERM)
    code = process.wait(timeout=30)

    assert code == refresh.EXIT_FAILED
    sent = alerts.read_text(encoding="utf-8").splitlines()
    assert len(sent) == 1
    assert "update-fundamentals was stopped after" in sent[0]
    with pytest.raises(ProcessLookupError, match="No such process"):
        os.kill(child, 0)


# --------------------------------------------------------------------------- #
# AC5 — the systemd units
# --------------------------------------------------------------------------- #


def _unit(name: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str  # type: ignore[assignment,method-assign] # systemd keys are case-sensitive
    parser.read_string((UNITS / name).read_text(encoding="utf-8"), source=name)
    return parser


def test_the_refresh_timer_fires_on_weekday_nights_in_new_york_time() -> None:
    timer = _unit("alphatrader-fundamentals.timer")["Timer"]

    assert timer["OnCalendar"] == "Mon..Fri *-*-* 02:15:00 America/New_York"
    assert timer["Unit"] == "alphatrader-fundamentals.service"


def test_a_refresh_missed_while_the_machine_was_off_never_fires_late() -> None:
    timer = _unit("alphatrader-fundamentals.timer")["Timer"]

    assert timer["Persistent"] == "false"


def test_systemd_stops_the_refresh_after_four_hours() -> None:
    service = _unit("alphatrader-fundamentals.service")["Service"]

    # RuntimeMaxSec= has no effect on a oneshot service, so the type matters too.
    assert (service["RuntimeMaxSec"], service["Type"]) == ("4h", "exec")


def test_the_refresh_ends_before_the_first_slot_of_the_day() -> None:
    start = ON_CALENDAR.match(_unit("alphatrader-fundamentals.timer")["Timer"]["OnCalendar"])
    slots = [
        ON_CALENDAR.match(_unit(path.name)["Timer"]["OnCalendar"])
        for path in sorted(UNITS.glob("alphatrader-tick-*.timer"))
    ]
    assert start is not None
    assert all(slot is not None for slot in slots)

    latest_end = int(start.group(1)) * 60 + int(start.group(2)) + 4 * 60
    first_slot = min(int(s.group(1)) * 60 + int(s.group(2)) for s in slots if s is not None)
    assert latest_end < first_slot


def test_the_refresh_service_is_an_unprivileged_unit_built_from_the_ticks_placeholders() -> None:
    service = _unit("alphatrader-fundamentals.service")["Service"]
    text = (UNITS / "alphatrader-fundamentals.service").read_text(encoding="utf-8")

    assert service["User"] == "@USER@"
    assert service["ExecStart"].startswith(
        "@UV@ run --frozen python scripts/refresh_fundamentals.py"
    )
    assert set(re.findall(r"@[A-Z_]+@", text)) == TICK_PLACEHOLDERS


@pytest.mark.parametrize(
    "name", ["alphatrader-fundamentals.service", "alphatrader-fundamentals.timer"]
)
def test_no_path_from_a_real_machine_appears_in_the_refresh_units(name: str) -> None:
    text = (UNITS / name).read_text(encoding="utf-8")

    assert not re.search(r"/(Users|home|root)/", text)


# --------------------------------------------------------------------------- #
# AC6 — the docs
# --------------------------------------------------------------------------- #


def test_the_scheduling_how_to_installs_the_refresh_units() -> None:
    page = (DOCS / "how-to" / "schedule-paper-operations.md").read_text(encoding="utf-8")

    assert "alphatrader-fundamentals.timer" in page
    assert "FUNDAMENTALS_PROVIDER=edgar" in page


def test_the_runbook_explains_the_skipped_line_and_a_failed_refresh() -> None:
    page = (DOCS / "how-to" / "operate-paper-trading.md").read_text(encoding="utf-8")

    assert "run-daily --skip-fundamentals" in page
    assert "fundamentals: skipped (--skip-fundamentals)" in page
    assert "alphatrader-fundamentals.service" in page
