r"""Refresh the stored fundamentals overnight, so decision-day scoring does not have to.

Run once per weekday night by `alphatrader-fundamentals.timer`, at 02:15 New
York. One run:

1. reads the operator config the tick reads, for its `alert_command` only;
2. reads the application's settings, so every secret the tick redacts is kept
   out of the log. Settings that do not load mean the secrets are unknown, and
   nothing is run;
3. runs `stock-screener update-fundamentals` once, from the repository root,
   streaming its output into the day's log;
4. logs the stage's summary line and how long it took.

The fundamentals refresh asks the SEC about every company and took 47 minutes
on the operations machine (P2-T2), too long for the pre-open scoring step on a
decision day. That step runs `run-daily --skip-fundamentals` instead and scores
what this refresh stored (P2-T9, P2-T11).

It takes **no lock**. The tick's lock serialises the slots, and this run is
hours away from every one of them; waiting on it could only let a slow refresh
hold up a tick, never the reverse. systemd stops it after four hours
(`RuntimeMaxSec=` in the unit), so it cannot still be writing when the 08:30
tick starts. That stop arrives as SIGTERM; the refresh passes it on to
`update-fundamentals`, waits for it to end, and counts the stop as a failure.

A non-zero exit, a stop or any exception sends one alert through the tick's
`alert_command` and exits non-zero. No alert command configured means the
failure is only logged. Nothing is retried: a second refresh started
automatically after a failure could run into the morning.

The refresh runs in the project's environment, as the tick does, rather than an
isolated PEP 723 one: it reuses the tick's config, redaction, log and alert, so
the two cannot drift. That is also why it declares no inline dependencies.

Exit codes: 0 the refresh succeeded; 1 it failed, was stopped, or did not run.

Usage (from the repository root):

    uv run --frozen python scripts/refresh_fundamentals.py \
        --config ~/.config/alphatrader/tick.toml --log-dir ~/.local/state/alphatrader/tick

See docs/how-to/schedule-paper-operations.md.
"""

from __future__ import annotations

import argparse
import signal
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import alphatrader_tick as tick

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from types import FrameType

EXIT_OK = 0
EXIT_FAILED = 1

#: The command this run exists to run, after `uv run --frozen stock-screener`.
REFRESH: tuple[str, ...] = ("update-fundamentals",)

#: The line `update-fundamentals` ends with: `fundamentals: processed=...`.
SUMMARY_PREFIX = "fundamentals:"

#: The exit code a child reports when it is not started because a stop came first.
NOT_STARTED = 143


class StopSignal:
    """Records a SIGTERM and passes it on to the running child.

    systemd's time limit (`RuntimeMaxSec=`) and a manual `systemctl stop` both
    arrive as SIGTERM. The handler raises nothing: it notes the stop and asks
    the child to end, so the run finishes through its ordinary path and sends
    its one alert, wherever in the run the signal landed.
    """

    def __init__(self) -> None:
        """Start with no stop received and no child running."""
        self._received = False
        self._child: subprocess.Popen[str] | None = None

    def handle(self, signum: int, frame: FrameType | None) -> None:
        """Note the stop, and terminate the child if one is running."""
        self._received = True
        child = self._child
        if child is not None and child.poll() is None:
            child.terminate()

    def received(self) -> bool:
        """Whether a SIGTERM has arrived."""
        return self._received

    def watch(self, child: subprocess.Popen[str] | None) -> None:
        """Set the child a stop is passed on to, or None once it has ended."""
        self._child = child


@dataclass(frozen=True)
class RefreshPaths:
    """Where a refresh reads and writes.

    Attributes:
        config: The tick's operator config file; only its alert command is read.
        log_dir: The tick's log directory; the refresh logs beside it.
        uv: The `uv` executable that runs `stock-screener`.
    """

    config: Path
    log_dir: Path
    uv: str


@dataclass
class RefreshEnvironment:
    """Everything a refresh touches outside itself, injectable for tests.

    Attributes:
        clock: The current instant, timezone-aware.
        run_command: Runs one command, streaming its output.
        send_alert: Sends one alert.
        secrets: Values to keep out of the log and the alert. `None` means the
            settings did not load, so they are unknown and nothing is run.
        stop_requested: Whether a stop (SIGTERM) has been received.
    """

    clock: Callable[[], datetime]
    run_command: Callable[[Sequence[str], Callable[[str], None]], int]
    send_alert: Callable[[Sequence[str], str], str]
    secrets: tuple[str, ...] | None = field(default_factory=tuple)
    stop_requested: Callable[[], bool] = lambda: False


def refresh_log_path(log_dir: Path, day: date) -> Path:
    """The refresh's log file for a day: `fundamentals-YYYY-MM-DD.log`."""
    return log_dir / f"fundamentals-{day.isoformat()}.log"


def run_child(
    argv: Sequence[str], on_line: Callable[[str], None], cwd: Path, stop: StopSignal
) -> int:
    """Run a command without a shell, streaming its combined output.

    A stop received while it runs is passed on to it (`StopSignal`), so a
    stopped refresh leaves nothing writing behind it. A stop received before
    it starts means it is never started.

    Args:
        argv: The command.
        on_line: Receives each line of stdout and stderr, in order.
        cwd: The working directory.
        stop: Where a SIGTERM is recorded and passed on.

    Returns:
        The exit code; 127 when the executable cannot be started, and
        `NOT_STARTED` when a stop came first.
    """
    if stop.received():
        on_line(f"not started: a stop was received before {argv[0]} could start")
        return NOT_STARTED
    try:
        process = subprocess.Popen(  # noqa: S603 - argv from this script, never a shell
            list(argv),
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        on_line(f"cannot start {argv[0]}: {exc.strerror}")
        return 127
    stop.watch(process)
    try:
        with process:
            if stop.received():  # the signal landed between the start and the watch
                process.terminate()
            assert process.stdout is not None  # noqa: S101 - set by stdout=PIPE
            for raw in process.stdout:
                on_line(raw.rstrip("\n"))
            return process.wait()
    finally:
        stop.watch(None)


def _elapsed(seconds: float) -> str:
    return str(timedelta(seconds=round(seconds)))


def _alert_message(day: date, failure: str) -> str:
    text = " ".join(f"AlphaTrader fundamentals {day.isoformat()}: FAILED: {failure}".split())
    limit = tick.ALERT_MAX_CHARS
    return text if len(text) <= limit else text[: limit - 1] + "…"


def run_refresh(paths: RefreshPaths, env: RefreshEnvironment) -> int:
    """Run one fundamentals refresh.

    Args:
        paths: The files the refresh uses.
        env: Its clock, command runner and alert sender.

    Returns:
        The exit code; see the module docstring.
    """
    redact = tick.Redactor(env.secrets or ())
    started = env.clock()
    day = started.astimezone(tick.SESSION_ZONE).date()
    log = tick.TickLog(refresh_log_path(paths.log_dir, day), redact, env.clock)
    alert_command: tuple[str, ...] = ()
    failure = ""
    try:
        log.line("fundamentals refresh start")
        try:
            alert_command = tick.load_config(paths.config).alert_command
        except tick.ConfigError as exc:
            alert_command = tick.alert_command_of(paths.config)
            log.line(f"config {paths.config} refused: {exc}; the refresh still runs")
        if env.secrets is None:
            failure = (
                "the application's settings did not load, so their secrets cannot be kept "
                "out of the log; nothing was run"
            )
        else:
            failure = _refresh(paths, env, started, log)
    except Exception as exc:  # any surprise still ends as a logged, alerted failure
        failure = f"the refresh raised {type(exc).__name__}: {exc}"
    finally:
        if failure:
            log.line(f"FAILED: {failure}")
            message = redact(_alert_message(day, failure))
            if alert_command:
                log.line(f"alert: {message}")
                log.line(env.send_alert(alert_command, message))
            else:
                log.line(f"alert (no alert_command configured): {message}")
        code = EXIT_FAILED if failure else EXIT_OK
        log.line(f"fundamentals refresh end, exit {code}")
        log.close()
    return code


def _refresh(
    paths: RefreshPaths, env: RefreshEnvironment, started: datetime, log: tick.TickLog
) -> str:
    """Run `update-fundamentals` once; return the failure, or empty on success."""
    summary: list[str] = []

    def keep(line: str) -> None:
        if line.startswith(SUMMARY_PREFIX):
            summary.append(line)
        log.line(f"  | {line}")

    argv = (paths.uv, "run", "--frozen", "stock-screener", *REFRESH)
    log.line(f"run: stock-screener {' '.join(REFRESH)}")
    code = env.run_command(argv, keep)
    elapsed = _elapsed((env.clock() - started).total_seconds())
    log.line(f"exit {code}: stock-screener {' '.join(REFRESH)} after {elapsed}")
    log.line(f"summary: {summary[-1] if summary else 'none printed'}")
    if env.stop_requested():
        return (
            f"update-fundamentals was stopped after {elapsed} (SIGTERM: systemd's "
            "4-hour limit, or a manual stop); it stores nothing until it finishes, so the "
            "previous fundamentals stand"
        )
    if code != 0:
        return f"update-fundamentals exited {code} after {elapsed}"
    return ""


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Refresh the stored fundamentals once, outside every slot.",
    )
    repo = Path(__file__).resolve().parents[1]
    parser.add_argument(
        "--repo",
        type=Path,
        default=repo,
        help="repository root the command runs from (default: this script's repository)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("~/.config/alphatrader/tick.toml"),
        help="the tick's operator config file; only its alert_command is used",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=Path("~/.local/state/alphatrader/tick"),
        help="the tick's log directory; the refresh logs beside the tick",
    )
    parser.add_argument("--uv", default="uv", help="the uv executable used to run stock-screener")
    return parser.parse_args(argv)


def _secrets_or_none() -> tuple[str, ...] | None:
    """Read the secrets, or `None` when the settings do not load.

    The error itself is not printed, because pydantic echoes the offending
    input, which may be a credential. Only its type is.
    """
    try:
        return tick.settings_secrets()
    except Exception as exc:  # reported by type only, never by text
        print(f"settings did not load ({type(exc).__name__}); see `uv run stock-screener --help`")
        return None


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and run one refresh.

    Args:
        argv: Arguments, without the program name. `None` reads `sys.argv`.

    Returns:
        The exit code.
    """
    import os

    args = _parse_args(argv)
    repo: Path = args.repo.resolve()
    # The application reads `.env` from the working directory, and the
    # command runs from the repository root, so the refresh does too.
    os.chdir(repo)
    stop = StopSignal()
    signal.signal(signal.SIGTERM, stop.handle)
    paths = RefreshPaths(
        config=args.config.expanduser(),
        log_dir=args.log_dir.expanduser(),
        uv=args.uv,
    )
    env = RefreshEnvironment(
        clock=lambda: datetime.now(UTC),
        run_command=lambda command, on_line: run_child(command, on_line, repo, stop),
        send_alert=tick.send_alert_command,
        secrets=_secrets_or_none(),
        stop_requested=stop.received,
    )
    return run_refresh(paths, env)


if __name__ == "__main__":
    raise SystemExit(main())
