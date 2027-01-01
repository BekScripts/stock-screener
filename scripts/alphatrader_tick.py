r"""Run whichever paper-operations step is due now. Called by the systemd timers.

One tick, start to finish:

1. open the day's log file (dated in New York time) under `--log-dir`;
2. read the operator config file (`--config`, TOML). Absent means
   `OBSERVE_ONLY` with no alert command;
3. refuse to run anything on a clock that is not NTP-synchronised;
4. take an exclusive lock, so two ticks never overlap;
5. decide what is due from the clock, the operational calendar and the config
   (`plan_tick`, a pure function);
6. at an open slot, run `paper-ops run-due` and nothing else. On the last
   session of the month, from 08:30 until 09:25, run `run-daily` alone: the
   decision admits only scores computed by 16:00, so they are computed before
   the open, from completed sessions' bars. That step belongs to the tick and is
   not a slot of the runtime's schedule. Fundamentals are refreshed nightly by
   `refresh_fundamentals.py`;
7. on a failure or a block, call the operator's alert command once.

Nothing is retried. A `run-due` that refuses (`BLOCKED: <code>: ...` or
`STOPPED: ...`) is a recorded refusal, and running it again in the same tick
would only repeat it, or race the next decision.

The tick runs in the project's environment, not an isolated PEP 723 one: the
slot times, windows and market calendar it decides by are the application's
own (`StrategyOperationsSchedule` over `operational_calendar()`), imported
rather than copied, so the two cannot drift. That is also why it declares no
inline dependencies.

Exit codes: 0 nothing due or every step succeeded; 1 a step failed, or the
tick refused to run (unsynchronised clock, bad config, calendar exhausted);
2 `run-due` reported a block; 3 another tick holds the lock.

Usage (from the repository root):

    uv run --frozen python scripts/alphatrader_tick.py \
        --config ~/.config/alphatrader/tick.toml --log-dir ~/.local/state/alphatrader/tick

    # Print what a tick would do at an instant, without running anything:
    uv run --frozen python scripts/alphatrader_tick.py --dry-run \\
        --at 2026-12-31T16:00:00-05:00

See docs/how-to/schedule-paper-operations.md.
"""

from __future__ import annotations

import argparse
import fcntl
import re
import shutil
import subprocess
import tomllib
from dataclasses import dataclass, field
from datetime import UTC, datetime, time
from pathlib import Path
from typing import TYPE_CHECKING, TextIO
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from stock_screener.execution import ExecutionCalendar
    from stock_screener.paper_operations.strategy_schedule import (
        StrategyOperationsSchedule,
    )

#: The exchange's zone. Every time of day the tick reasons about is in it.
SESSION_ZONE = ZoneInfo("America/New_York")

#: The modes a tick may pass to `run-due`. There is no live mode.
ALLOWED_MODES: tuple[str, ...] = ("OBSERVE_ONLY", "EXTERNAL_PAPER")
DEFAULT_MODE = "OBSERVE_ONLY"

#: Keys the operator config file may hold. Anything else is refused, so a typo
#: such as `alert_comand` cannot silently turn alerts off.
CONFIG_KEYS: frozenset[str] = frozenset({"mode", "alert_command"})

#: The schedule id `paper-ops run-due` builds its schedule under.
SCHEDULE_ID = "ALPHATRADER_PAPER_V1_1"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_BLOCKED = 2
EXIT_BUSY = 3

#: The purpose of the pre-open scoring step (P2-T11). A tick concept only: the
#: runtime's schedule has no such slot, and its fingerprint does not know it.
PRE_DECISION_PURPOSE = "PRE_DECISION_SCORE"

#: When that step may start, New York time: at or after the first, before the
#: second. It ends before the 09:30 open.
PRE_DECISION_OPENS = time(8, 30)
PRE_DECISION_CLOSES = time(9, 25)

#: What it runs. The fundamentals refresh takes most of an hour, so it runs
#: nightly instead (`refresh_fundamentals.py`, P2-T9). The bar bound keeps a
#: partial pre-market bar dated the decision session out of the scores.
RUN_DAILY: tuple[str, ...] = ("run-daily", "--skip-fundamentals", "--bars-before-score-date")

#: A refusal line from `run-due` (P1-T9): `BLOCKED: CODE: ...` or `STOPPED: ...`.
_REFUSAL = re.compile(r"^(BLOCKED|STOPPED): (?:([A-Z][A-Z0-9_]*):)?")
#: The slot line `run-due` prints after it ran one.
_SLOT_LINE = re.compile(r"^\s*slot\s*:\s*(\S+) for (\S+)\s*$")

#: Alert messages are one line and kept short enough for a phone notification.
ALERT_MAX_CHARS = 300


class ConfigError(Exception):
    """The operator config file cannot be used."""


@dataclass(frozen=True)
class OperatorConfig:
    """What the operator chose for the schedule.

    Attributes:
        mode: The mode passed to `run-due`, one of `ALLOWED_MODES`.
        alert_command: The argv of the alert command, without the message.
            Empty means failures are logged only.
    """

    mode: str = DEFAULT_MODE
    alert_command: tuple[str, ...] = ()


def parse_config(text: str) -> OperatorConfig:
    """Read the operator config from TOML text.

    Args:
        text: The file's contents.

    Returns:
        The config. A key left out takes its default.

    Raises:
        ConfigError: The text is not TOML, holds an unknown key, names a mode
            other than `OBSERVE_ONLY` or `EXTERNAL_PAPER`, or gives an
            `alert_command` that is not a non-empty list of non-empty strings.
            A string is refused rather than split, because splitting it is a
            shell's job and no shell is involved.
    """
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"not valid TOML: {exc}") from exc
    unknown = sorted(set(raw) - CONFIG_KEYS)
    if unknown:
        raise ConfigError(f"unknown key(s) {', '.join(unknown)}; allowed: mode, alert_command")
    mode = raw.get("mode", DEFAULT_MODE)
    if mode not in ALLOWED_MODES:
        raise ConfigError(
            f"mode {mode!r} is refused; it must be OBSERVE_ONLY or EXTERNAL_PAPER. "
            "There is no live mode"
        )
    command = raw.get("alert_command", [])
    if not isinstance(command, list) or not all(isinstance(a, str) and a for a in command):
        raise ConfigError(
            "alert_command must be a list of non-empty strings, such as "
            '["/usr/local/bin/alphatrader-alert"]'
        )
    if "alert_command" in raw and not command:
        raise ConfigError("alert_command is empty; leave the key out to log only")
    return OperatorConfig(mode=str(mode), alert_command=tuple(command))


def load_config(path: Path) -> OperatorConfig:
    """Read the operator config file.

    Args:
        path: Where the file is.

    Returns:
        The config, or the defaults when the file does not exist.

    Raises:
        ConfigError: The file exists and is not a valid config.
    """
    if not path.exists():
        return OperatorConfig()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read {path}: {exc.strerror}") from exc
    return parse_config(text)


def alert_command_of(path: Path) -> tuple[str, ...]:
    """Recover only the alert command from a config file that failed to load.

    A config refused for its mode should still be able to say so on the
    owner's phone. This returns the command when that one key is valid and
    nothing otherwise; it never makes the rest of the file usable.

    Args:
        path: The config file.

    Returns:
        The alert argv, or empty.
    """
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return ()
    command = raw.get("alert_command")
    if isinstance(command, list) and command and all(isinstance(a, str) and a for a in command):
        return tuple(command)
    return ()


def tick_schedule(calendar: ExecutionCalendar) -> StrategyOperationsSchedule:
    """Build the schedule `paper-ops run-due` uses, over a calendar.

    Slot times and windows are the class defaults, exactly as `run-due` builds
    them; the tick never chooses a time of its own.

    Args:
        calendar: The market sessions.

    Returns:
        The V1.1 schedule.
    """
    from stock_screener.paper_operations.strategy_schedule import (
        StrategyOperationsSchedule,
    )

    return StrategyOperationsSchedule(
        schedule_id=SCHEDULE_ID, timezone=str(SESSION_ZONE), calendar=calendar
    )


@dataclass(frozen=True)
class TickPlan:
    """What one tick should do.

    Attributes:
        local_time: The instant, in New York time.
        commands: `stock-screener` argument lists to run, in order. Empty when
            nothing is due.
        session: The session of the open slot or pre-open step, or empty.
        purpose: The open slot's purpose, `PRE_DECISION_SCORE`, or empty.
        refusal: Why the tick must run nothing and fail, or empty.
        reason: One line saying why this is the plan.
    """

    local_time: datetime
    commands: tuple[tuple[str, ...], ...] = ()
    session: str = ""
    purpose: str = ""
    refusal: str = ""
    reason: str = ""


def plan_tick(now: datetime, calendar: ExecutionCalendar, config: OperatorConfig) -> TickPlan:
    """Decide what a tick at an instant runs. Pure: no clock, no I/O.

    Args:
        now: The instant. Must be timezone-aware.
        calendar: The market sessions, from `operational_calendar()`.
        config: The operator's config.

    Returns:
        The plan. Any open slot runs `run-due` alone. With no slot open, the
        pre-open window on a month's last session runs `run-daily` alone, and
        any other instant runs nothing. An instant past the calendar's last
        session is a refusal: a tick that cannot know whether today is a session
        must say so rather than run nothing quietly for months.

    Raises:
        ValueError: `now` is naive.
    """
    if now.tzinfo is None:
        raise ValueError("a tick's instant must be timezone-aware")
    local = now.astimezone(SESSION_ZONE)
    today = local.date().isoformat()
    last = calendar.sessions[-1]
    if today > last:
        return TickPlan(
            local_time=local,
            refusal=(
                f"CALENDAR_EXHAUSTED: the operational calendar ends at {last}, so "
                f"{today} cannot be placed; extend the calendar"
            ),
        )
    schedule = tick_schedule(calendar)
    slot = schedule.slot_for(now.isoformat())
    if slot is None:
        if _pre_decision_step_is_due(local, calendar):
            return TickPlan(
                local_time=local,
                commands=(RUN_DAILY,),
                session=today,
                purpose=PRE_DECISION_PURPOSE,
                reason=f"{PRE_DECISION_PURPOSE} step for {today} may start until "
                f"{PRE_DECISION_CLOSES.strftime('%H:%M')}",
            )
        why = "not a market session" if today not in calendar else "no slot is open"
        return TickPlan(local_time=local, reason=f"nothing due: {why}")
    run_due = ("paper-ops", "run-due", "--mode", config.mode)
    purpose = str(slot.purpose)
    return TickPlan(
        local_time=local,
        commands=(run_due,),
        session=slot.session,
        purpose=purpose,
        reason=f"{purpose} slot for {slot.session} is open until "
        f"{slot.window_closes_at().strftime('%H:%M')}",
    )


def _pre_decision_step_is_due(local: datetime, calendar: ExecutionCalendar) -> bool:
    """Whether a New York instant is in the pre-open window of a decision session.

    The month end is the strategy's own rule over the calendar, never weekday
    arithmetic, so the step and the decision always fall on the same session.
    """
    from stock_screener.strategies import is_decision_session

    return PRE_DECISION_OPENS <= local.time() < PRE_DECISION_CLOSES and is_decision_session(
        local.date().isoformat(), calendar=calendar
    )


class Redactor:
    """Remove secret values from text before it is logged or sent."""

    def __init__(self, secrets: Sequence[str]) -> None:
        """Hold the values to remove.

        Args:
            secrets: Secret values. Empty strings are ignored. Longer values
                are removed first, so one secret containing another is not
                left half-visible.
        """
        self._secrets = sorted({s for s in secrets if s}, key=len, reverse=True)

    def __call__(self, text: str) -> str:
        """Return the text with every secret replaced by `[REDACTED]`."""
        for secret in self._secrets:
            text = text.replace(secret, "[REDACTED]")
        return text


def settings_secrets() -> tuple[str, ...]:
    """Read every credential the application's settings hold.

    Read through `get_settings()`, the one place that reads the environment, so
    the tick redacts exactly what the commands it runs could know.

    Returns:
        Every non-empty `SecretStr` value.
    """
    from pydantic import SecretStr

    from stock_screener.config import get_settings

    settings = get_settings()
    values: list[str] = []
    for name in type(settings).model_fields:
        value = getattr(settings, name)
        if isinstance(value, SecretStr) and value.get_secret_value():
            values.append(value.get_secret_value())
    return tuple(values)


class TickLog:
    """Write timestamped, redacted lines to the day's log file and stdout."""

    def __init__(self, path: Path, redact: Redactor, clock: Callable[[], datetime]) -> None:
        """Open the log for appending.

        Args:
            path: The dated log file. Its directory is created if missing.
            redact: Applied to every line.
            clock: Stamps each line.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._redact = redact
        self._clock = clock
        self._file: TextIO = path.open("a", encoding="utf-8")

    def line(self, message: str) -> None:
        """Write one line."""
        stamp = self._clock().astimezone(SESSION_ZONE).isoformat(timespec="seconds")
        text = f"{stamp} {self._redact(message.rstrip())}"
        self._file.write(text + "\n")
        self._file.flush()
        print(text, flush=True)

    def close(self) -> None:
        """Close the file."""
        self._file.close()


def log_path(log_dir: Path, now: datetime) -> Path:
    """The dated log file for an instant: `tick-YYYY-MM-DD.log`, New York date."""
    return log_dir / f"tick-{now.astimezone(SESSION_ZONE).date().isoformat()}.log"


def run_streaming(argv: Sequence[str], on_line: Callable[[str], None], cwd: Path) -> int:
    """Run a command without a shell, streaming its combined output.

    No timeout: killing `run-due` midway through an execution would leave
    orders unresolved, which is worse than a long run. An overrun shows up as
    the next tick finding the lock held.

    Args:
        argv: The command.
        on_line: Receives each line of stdout and stderr, in order.
        cwd: The working directory.

    Returns:
        The exit code, or 127 when the executable cannot be started.
    """
    try:
        process = subprocess.Popen(  # noqa: S603 - argv from the tick, never a shell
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
    with process:
        assert process.stdout is not None  # noqa: S101 - set by stdout=PIPE
        for raw in process.stdout:
            on_line(raw.rstrip("\n"))
        return process.wait()


def send_alert_command(argv: Sequence[str], message: str, *, timeout: float = 60.0) -> str:
    """Run the alert command with the message as its one final argument.

    Args:
        argv: The configured command.
        message: One line.
        timeout: Seconds before the alert command is abandoned, so a hung
            notifier cannot hold the tick's lock.

    Returns:
        What happened, for the log.
    """
    try:
        result = subprocess.run(  # noqa: S603 - argv from the operator config, never a shell
            [*argv, message],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return f"alert command timed out after {timeout:.0f}s"
    except OSError as exc:
        return f"alert command could not start: {exc.strerror}"
    if result.returncode != 0:
        return f"alert command exited {result.returncode}"
    return "alert sent"


def ntp_synchronised() -> bool:
    """Ask systemd whether the clock is NTP-synchronised.

    Returns:
        True only when `timedatectl` answers `yes`. A missing `timedatectl`, an
        error or any other answer is False: a run at the wrong time is worse
        than no run.
    """
    binary = shutil.which("timedatectl")
    if binary is None:
        return False
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv
            [binary, "show", "-p", "NTPSynchronized", "--value"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip() == "yes"


@dataclass
class TickEnvironment:
    """Everything a tick touches outside itself, injectable for tests.

    Attributes:
        clock: The current instant, timezone-aware.
        clock_synchronised: Whether the system clock can be trusted.
        run_command: Runs one command, streaming its output.
        send_alert: Sends one alert.
        calendar: The operational market calendar.
        secrets: Values to keep out of logs and alerts. `None` means the
            application's settings did not load, so the secrets are unknown
            and the tick runs nothing.
    """

    clock: Callable[[], datetime]
    clock_synchronised: Callable[[], bool]
    run_command: Callable[[Sequence[str], Callable[[str], None]], int]
    send_alert: Callable[[Sequence[str], str], str]
    calendar: ExecutionCalendar
    secrets: tuple[str, ...] | None = field(default_factory=tuple)


@dataclass(frozen=True)
class TickPaths:
    """Where a tick reads and writes.

    Attributes:
        config: The operator config file.
        log_dir: Where the dated log files go.
        lock: The lock file.
        uv: The `uv` executable that runs `stock-screener`.
    """

    config: Path
    log_dir: Path
    lock: Path
    uv: str


@dataclass
class _Outcome:
    """How a tick ended."""

    code: int = EXIT_OK
    alert: str = ""


class _Lock:
    """A non-blocking exclusive `flock` on a file, held until released."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._file = path.open("a")

    def acquire(self) -> bool:
        """Take the lock, or return False at once if another holder has it."""
        try:
            fcntl.flock(self._file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def release(self) -> None:
        """Release the lock and close the file."""
        self._file.close()


def _alert_message(plan_time: datetime, body: str) -> str:
    stamp = plan_time.strftime("%Y-%m-%d %H:%M ET")
    text = " ".join(f"AlphaTrader tick {stamp}: {body}".split())
    return text if len(text) <= ALERT_MAX_CHARS else text[: ALERT_MAX_CHARS - 1] + "…"


def run_tick(paths: TickPaths, env: TickEnvironment) -> int:
    """Run one tick.

    Args:
        paths: The files the tick uses.
        env: Its clock, checks, command runner and alert sender.

    Returns:
        The exit code; see the module docstring.
    """
    redact = Redactor(env.secrets or ())
    started = env.clock()
    log = TickLog(log_path(paths.log_dir, started), redact, env.clock)
    alert_command: tuple[str, ...] = ()
    outcome = _Outcome()
    try:
        log.line("tick start")
        try:
            config = load_config(paths.config)
        except ConfigError as exc:
            alert_command = alert_command_of(paths.config)
            outcome = _Outcome(EXIT_FAILED, f"FAILED: config {paths.config} refused: {exc}")
            log.line(outcome.alert)
            return outcome.code
        alert_command = config.alert_command
        if not paths.config.exists():
            log.line(f"no config at {paths.config}; mode {config.mode}, alerts log only")
        log.line(f"mode {config.mode}")
        if env.secrets is None:
            outcome = _fail(
                log,
                "FAILED: the application's settings did not load, so their secrets "
                "cannot be kept out of the log; nothing was run",
            )
            return outcome.code
        try:
            outcome = _run_locked(paths, env, config, log)
        except Exception as exc:  # any surprise still ends as a logged, alerted failure
            outcome = _fail(log, f"FAILED: the tick raised {type(exc).__name__}: {exc}")
        return outcome.code
    finally:
        if outcome.alert:
            _alert(
                alert_command,
                _alert_message(started.astimezone(SESSION_ZONE), outcome.alert),
                env,
                redact,
                log,
            )
        log.line(f"tick end, exit {outcome.code}")
        log.close()


def _alert(
    command: tuple[str, ...], message: str, env: TickEnvironment, redact: Redactor, log: TickLog
) -> None:
    """Send the tick's one alert, or log that there is nowhere to send it."""
    safe = redact(message)
    if not command:
        log.line(f"alert (no alert_command configured): {safe}")
        return
    log.line(f"alert: {safe}")
    log.line(env.send_alert(command, safe))


def _run_locked(
    paths: TickPaths, env: TickEnvironment, config: OperatorConfig, log: TickLog
) -> _Outcome:
    """Check the clock, take the lock and run the plan."""
    if not env.clock_synchronised():
        return _fail(log, "REFUSED: the system clock is not NTP-synchronised; nothing was run")
    lock = _Lock(paths.lock)
    if not lock.acquire():
        lock.release()
        message = f"BUSY: another tick holds {paths.lock}; nothing was run"
        log.line(message)
        return _Outcome(EXIT_BUSY, message)
    try:
        return _execute(paths, env, config, log)
    finally:
        lock.release()


def _fail(log: TickLog, message: str) -> _Outcome:
    log.line(message)
    return _Outcome(EXIT_FAILED, message)


def _execute(
    paths: TickPaths, env: TickEnvironment, config: OperatorConfig, log: TickLog
) -> _Outcome:
    """Run each planned command once, stopping at the first that does not succeed."""
    plan = plan_tick(env.clock(), env.calendar, config)
    if plan.refusal:
        return _fail(log, f"REFUSED: {plan.refusal}")
    if not plan.commands:
        log.line(plan.reason)
        return _Outcome()
    log.line(plan.reason)
    for args in plan.commands:
        if args != RUN_DAILY:
            still = plan_tick(env.clock(), env.calendar, config)
            if (still.session, still.purpose) != (plan.session, plan.purpose):
                return _fail(
                    log,
                    f"FAILED: the {plan.purpose} window for {plan.session} closed before "
                    "run-due could start; nothing is run late",
                )
        lines: list[str] = []

        def keep(line: str, sink: list[str] = lines) -> None:
            sink.append(line)
            log.line(f"  | {line}")

        argv = (paths.uv, "run", "--frozen", "stock-screener", *args)
        log.line(f"run: stock-screener {' '.join(args)}")
        code = env.run_command(argv, keep)
        log.line(f"exit {code}: stock-screener {' '.join(args)}")
        if args == RUN_DAILY:
            if code != 0:
                return _fail(
                    log,
                    f"FAILED: run-daily exited {code} on the {plan.purpose} step for "
                    f"{plan.session}. Not retried",
                )
            log.line(f"ok: {plan.purpose} for {plan.session}")
            continue
        return _judge_run_due(code, lines, plan, log)
    return _Outcome()


def _judge_run_due(code: int, lines: Sequence[str], plan: TickPlan, log: TickLog) -> _Outcome:
    """Classify a finished `run-due`: success, a recorded refusal, or a failure."""
    if code == 1:
        for line in lines:
            match = _REFUSAL.match(line)
            if match:
                code_name = match.group(2) or "UNCODED"
                message = (
                    f"BLOCKED: run-due {match.group(1)} {code_name} on the {plan.purpose} "
                    f"slot for {plan.session}; see the run journal. Not retried"
                )
                log.line(message)
                return _Outcome(EXIT_BLOCKED, message)
    if code != 0:
        return _fail(
            log, f"FAILED: run-due exited {code} on the {plan.purpose} slot for {plan.session}"
        )
    ran = [m.groups() for m in map(_SLOT_LINE.match, lines) if m]
    if (plan.purpose, plan.session) not in ran:
        return _fail(
            log,
            f"FAILED: the tick expected the {plan.purpose} slot for {plan.session} but run-due "
            "ran no such slot; its calendar and the operational calendar disagree",
        )
    log.line(f"ok: {plan.purpose} for {plan.session}")
    return _Outcome()


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run whichever paper-operations step is due now.",
    )
    repo = Path(__file__).resolve().parents[1]
    parser.add_argument(
        "--repo",
        type=Path,
        default=repo,
        help="repository root the commands run from (default: this script's repository)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("~/.config/alphatrader/tick.toml"),
        help="operator config file (TOML: mode, alert_command). Absent means OBSERVE_ONLY",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=Path("~/.local/state/alphatrader/tick"),
        help="directory for the dated log files",
    )
    parser.add_argument(
        "--lock-file",
        type=Path,
        default=None,
        help="lock file (default: tick.lock in --log-dir)",
    )
    parser.add_argument(
        "--uv",
        default="uv",
        help="the uv executable used to run stock-screener",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print what the tick would run and run nothing",
    )
    parser.add_argument(
        "--at",
        default="",
        help="with --dry-run only: plan for this ISO-8601 instant with an offset instead of now",
    )
    return parser.parse_args(argv)


def _dry_run(args: argparse.Namespace, calendar: ExecutionCalendar) -> int:
    try:
        config = load_config(args.config.expanduser())
    except ConfigError as exc:
        print(f"config refused: {exc}")
        return EXIT_FAILED
    now = datetime.fromisoformat(args.at) if args.at else datetime.now(UTC)
    if now.tzinfo is None:
        print("--at needs an offset, such as 2026-12-31T16:00:00-05:00")
        return EXIT_FAILED
    plan = plan_tick(now, calendar, config)
    print(f"at {plan.local_time.isoformat()} (mode {config.mode}):")
    if plan.refusal:
        print(f"  REFUSED: {plan.refusal}")
        return EXIT_FAILED
    print(f"  {plan.reason}")
    for command in plan.commands:
        print(f"  would run: stock-screener {' '.join(command)}")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and run one tick.

    Args:
        argv: Arguments, without the program name. `None` reads `sys.argv`.

    Returns:
        The exit code.
    """
    import os

    from stock_screener.paper_runtime.operational_calendar import operational_calendar

    args = _parse_args(argv)
    calendar = operational_calendar()
    if args.at and not args.dry_run:
        print("--at is only allowed with --dry-run; a real tick always uses the clock")
        return EXIT_FAILED
    if args.dry_run:
        return _dry_run(args, calendar)
    repo: Path = args.repo.resolve()
    # The application reads `.env` from the working directory, and the
    # commands run from the repository root, so the tick does too.
    os.chdir(repo)
    log_dir: Path = args.log_dir.expanduser()
    paths = TickPaths(
        config=args.config.expanduser(),
        log_dir=log_dir,
        lock=(args.lock_file or log_dir / "tick.lock").expanduser(),
        uv=args.uv,
    )
    env = TickEnvironment(
        clock=lambda: datetime.now(UTC),
        clock_synchronised=ntp_synchronised,
        run_command=lambda command, on_line: run_streaming(command, on_line, repo),
        send_alert=send_alert_command,
        calendar=calendar,
        secrets=_secrets_or_none(),
    )
    return run_tick(paths, env)


def _secrets_or_none() -> tuple[str, ...] | None:
    """Read the secrets, or `None` when the settings do not load.

    The error itself is not printed, because pydantic echoes the offending
    input, which may be a credential. Only its type is.
    """
    try:
        return settings_secrets()
    except Exception as exc:  # reported by type only, never by text
        print(f"settings did not load ({type(exc).__name__}); see `uv run stock-screener --help`")
        return None


if __name__ == "__main__":
    raise SystemExit(main())
