r"""Publish a read-only digest of one paper-trading day to the records repository.

Run once per weekday after the last slot, by `alphatrader-digest.timer`. One run:

1. reads the operator config the tick reads, for its `alert_command` only;
2. reads the application's settings, so every secret the tick redacts, plus the
   paper account id, is kept out of the digest. Settings that do not load mean
   the secrets are unknown, and nothing is published;
3. takes the tick's lock, waiting up to ten minutes for a running tick, so a
   digest never reads the runtime while a tick is changing it;
4. runs the `paper-ops` commands that only read (`status`, `runtime-status`,
   `show-incidents`, `verify-journal`) and keeps their output;
5. copies the New York day's tick log;
6. exports the records created or changed that day under
   `.operations/runtime/decisions/`, `execution/`, `portfolio/` and
   `reconciliations/`, read through the application's own readers. A
   reconciliation report has no reader, so it is copied unchanged.
   `.operations/request_audit/` is never read;
7. releases the lock, writes `<records>/YYYY/MM/YYYY-MM-DD/` with a
   `SHA256SUMS`, commits it as `digest YYYY-MM-DD` if anything changed, and
   pushes.

Nothing is written under the operations root, `.evidence/` or any database:
every runtime file is opened for reading only. The day's directory is the only
thing the digest writes, apart from its own log beside the tick's.

Any failure is collected rather than ending the run: a digest that says which
command failed is more use to the reviewer than none. After the push, one alert
names the failures, through the tick's `alert_command`, and the exit is
non-zero. A digest failure never touches the tick or the runtime.

The digest runs in the project's environment, as the tick does, rather than an
isolated PEP 723 one: it reuses the tick's lock, config, redaction and alert,
and the application's record readers, so the two cannot drift. That is also why
it declares no inline dependencies.

Exit codes: 0 published; 1 a failure (the digest may still have been
published, without what failed); 3 a tick held the lock for the whole wait.

Usage (from the repository root):

    uv run --frozen python scripts/publish_ops_digest.py \
        --records ~/alphatrader-records \
        --config ~/.config/alphatrader/tick.toml --log-dir ~/.local/state/alphatrader/tick

See docs/how-to/publish-the-daily-digest.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import alphatrader_tick as tick

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_BUSY = 3

#: How long a digest waits for a running tick to release the lock.
LOCK_WAIT_SECONDS = 600.0
#: How often it tries the lock while it waits.
LOCK_POLL_SECONDS = 5.0

#: The `paper-ops` commands a digest runs. Each was checked to write nothing:
#: their stores only read, and a missing file reads as absent rather than being
#: created. Nothing that arms, resumes, runs or records belongs here.
READ_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("paper-ops", "status"),
    ("paper-ops", "runtime-status"),
    ("paper-ops", "show-incidents"),
    ("paper-ops", "verify-journal"),
)

#: The runtime namespaces whose records are exported, under `<root>/runtime/`.
RECORD_KINDS: tuple[str, ...] = ("decisions", "execution", "portfolio", "reconciliations")

#: The checksum file, covering every other file in the day's directory.
SUMS_NAME = "SHA256SUMS"


class DigestError(Exception):
    """A step of the digest could not be completed."""


@dataclass(frozen=True)
class DigestPaths:
    """Where a digest reads and writes.

    Attributes:
        repo: The repository root the `paper-ops` commands run from.
        operations_root: The runtime's operations root, read only.
        records: The clone of the records repository.
        config: The tick's operator config file.
        log_dir: The tick's log directory; the digest logs beside it.
        lock: The tick's lock file.
        uv: The `uv` executable that runs `stock-screener`.
    """

    repo: Path
    operations_root: Path
    records: Path
    config: Path
    log_dir: Path
    lock: Path
    uv: str


@dataclass
class DigestEnvironment:
    """Everything a digest touches outside itself, injectable for tests.

    Attributes:
        clock: The current instant, timezone-aware.
        run_command: Runs one command, streaming its output.
        send_alert: Sends one alert.
        secrets: Values to keep out of the digest. `None` means the settings
            did not load, so they are unknown and nothing is published.
        sleep: Waits between attempts on the lock.
        lock_wait: Seconds to wait for the lock before giving up.
        lock_poll: Seconds between attempts.
    """

    clock: Callable[[], datetime]
    run_command: Callable[[Sequence[str], Callable[[str], None]], int]
    send_alert: Callable[[Sequence[str], str], str]
    secrets: tuple[str, ...] | None = ()
    sleep: Callable[[float], None] = time.sleep
    lock_wait: float = LOCK_WAIT_SECONDS
    lock_poll: float = LOCK_POLL_SECONDS


@dataclass
class _Digest:
    """What one run has collected so far."""

    files: dict[str, str] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)


def digest_secrets() -> tuple[str, ...]:
    """Every value the digest must not publish.

    The tick's secrets, read the way the tick reads them, plus the paper
    account id, which is a plain setting rather than a credential and so is not
    among them.

    Returns:
        The values.
    """
    from stock_screener.config import get_settings

    account = get_settings().alpaca_paper_account_id or ""
    return (*tick.settings_secrets(), account) if account else tick.settings_secrets()


def digest_log_path(log_dir: Path, day: date) -> Path:
    """The digest's own log file for a day: `digest-YYYY-MM-DD.log`."""
    return log_dir / f"digest-{day.isoformat()}.log"


def day_directory(records: Path, day: date) -> Path:
    """Where a day's digest goes: `<records>/YYYY/MM/YYYY-MM-DD/`."""
    return records / f"{day:%Y}" / f"{day:%m}" / day.isoformat()


def changed_on(path: Path, day: date) -> bool:
    """Whether a file was created or last changed on a New York date."""
    moment = datetime.fromtimestamp(path.stat().st_mtime, tz=tick.SESSION_ZONE)
    return moment.date() == day


def changed_files(operations_root: Path, kind: str, day: date) -> tuple[Path, ...]:
    """Every file under one runtime namespace changed on a day, sorted.

    Args:
        operations_root: The operations root.
        kind: One of `RECORD_KINDS`.
        day: The New York date.

    Returns:
        The files. Empty when the namespace does not exist.
    """
    base = operations_root / "runtime" / kind
    if not base.is_dir():
        return ()
    return tuple(p for p in sorted(base.rglob("*")) if p.is_file() and changed_on(p, day))


def export_decisions(operations_root: Path, day: date) -> list[dict[str, Any]]:
    """Summarise each decision written or advanced on a day.

    Read through `StrategyDecisionStore`, which verifies each decision against
    its own fingerprint.

    Returns:
        Per decision: its session, status, execution session, selected
        securities with their target weights, and exits.
    """
    from stock_screener.paper_runtime import StrategyDecisionStore

    store = StrategyDecisionStore(operations_root)
    rows: list[dict[str, Any]] = []
    for path in changed_files(operations_root, "decisions", day):
        if path.parent != store.directory or path.suffix != ".json":
            continue
        record = store.read(path.stem)
        if record is None:
            continue
        decision = record.decision
        rows.append(
            {
                "decision_session": decision.decision_session,
                "status": str(record.status),
                "first_execution_session": decision.first_execution_session,
                "decision_fingerprint": record.decision_fingerprint,
                "selections": [
                    {
                        "identity": row.identity.label,
                        "rank": row.rank,
                        "target_weight": row.desired_weight,
                    }
                    for row in decision.selections
                ],
                "exits": [identity.label for identity in decision.exits],
            }
        )
    return rows


def export_executions(operations_root: Path, day: date) -> list[dict[str, Any]]:
    """Summarise each order the execution journal recorded anything for on a day.

    Read through `ExecutionStore`, which verifies the journal's chain, and
    replayed by the journal itself, so each order is reported as it now stands.

    The security is the order's durable identity (`COMPANY:<id>`), the key the
    decision export uses too. The journal deliberately does not restore a
    ticker: a ticker is a dated display attribute, and a reassigned one must
    never read as the same company.

    Returns:
        Per order: its security, side, quantity, state, filled quantity and
        volume-weighted fill price (`None` when nothing filled).
    """
    from stock_screener.execution import ExecutionStore

    base = operations_root / "runtime" / "execution"
    if not base.is_dir():
        return []
    store = ExecutionStore(base)
    journal = store.load_journal()
    touched = {
        record.event.order_id
        for path, record in zip(store.record_paths(), journal.records, strict=True)
        if changed_on(path, day)
    }
    ledger = journal.derive()
    rows: list[dict[str, Any]] = []
    for order_id in sorted(touched):
        status = ledger.statuses.get(order_id)
        if status is None:
            continue
        order = status.order
        price = status.vwap
        rows.append(
            {
                "order_id": order_id,
                "security": order.identity.label,
                "side": str(order.side),
                "quantity": str(order.quantity),
                "status": str(status.state),
                "filled_quantity": str(status.cumulative_filled_quantity),
                "fill_price": None if price is None else str(price),
                "reason": status.reason,
            }
        )
    return rows


def export_portfolio(operations_root: Path, day: date) -> list[dict[str, Any]]:
    """Each accounting ledger record written on a day.

    Read through `PortfolioStore`, which verifies the ledger's chain.

    Returns:
        The records, as the ledger serialises them.
    """
    from stock_screener.portfolio_accounting import PortfolioStore

    base = operations_root / "runtime" / "portfolio"
    if not base.is_dir():
        return []
    store = PortfolioStore(base)
    ledger = store.load_ledger()
    return [
        record.as_json()
        for path, record in zip(store.record_paths(), ledger.records, strict=True)
        if changed_on(path, day)
    ]


def export_reconciliations(operations_root: Path, day: date) -> dict[str, str]:
    """Each reconciliation report written on a day, copied unchanged.

    No reader for these reports exists in the application, so they are copied
    rather than parsed a second way. Each holds its verdict and every
    difference it found.

    Returns:
        `{file name: content}`.
    """
    base = operations_root / "runtime" / "reconciliations"
    return {
        path.name: path.read_text(encoding="utf-8")
        for path in changed_files(operations_root, "reconciliations", day)
        if path.parent == base and path.suffix == ".json"
    }


def sha256sums(files: dict[str, bytes]) -> str:
    """The `SHA256SUMS` text for a set of files, in `sha256sum` format."""
    return "".join(
        f"{hashlib.sha256(content).hexdigest()}  {name}\n"
        for name, content in sorted(files.items())
    )


def run_git(records: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run one git command in the records clone, without a shell.

    Args:
        records: The clone.
        *args: The git arguments.

    Returns:
        The finished process, output captured.
    """
    return subprocess.run(  # noqa: S603 - fixed git argv, never a shell
        ["git", "-C", str(records), *args],  # noqa: S607 - git from PATH, as an operator runs it
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )


def _git(records: Path, *args: str) -> str:
    result = run_git(records, *args)
    if result.returncode != 0:
        detail = " ".join((result.stderr or result.stdout).split())
        raise DigestError(f"git {args[0]} exited {result.returncode}: {detail}")
    return result.stdout


def _require_clone(paths: DigestPaths) -> None:
    """Refuse a records directory that is not a separate git clone."""
    records = paths.records.resolve()
    for forbidden in (paths.repo.resolve(), paths.operations_root.resolve()):
        if records == forbidden or forbidden in records.parents:
            raise DigestError(
                f"the records clone must be a separate clone, so the digest never writes "
                f"into the repository or the runtime; {records} lies inside {forbidden}"
            )
    if not (records / ".git").exists():
        raise DigestError(f"{records} is not a git clone; clone the records repository there")


def _acquire(paths: DigestPaths, env: DigestEnvironment, log: tick.TickLog) -> tick._Lock | None:
    """Take the tick's lock, waiting for a running tick up to the limit."""
    lock = tick._Lock(paths.lock)
    waited = 0.0
    while not lock.acquire():
        if waited >= env.lock_wait:
            lock.release()
            return None
        if waited == 0:
            log.line(f"a tick holds {paths.lock}; waiting up to {env.lock_wait:.0f}s")
        env.sleep(env.lock_poll)
        waited += env.lock_poll
    return lock


def _command_output(
    args: tuple[str, ...], paths: DigestPaths, env: DigestEnvironment, digest: _Digest
) -> str:
    """Run one read command and return its transcript."""
    lines: list[str] = []
    argv = (paths.uv, "run", "--frozen", "stock-screener", *args)
    code = env.run_command(argv, lines.append)
    if code != 0:
        digest.failures.append(f"stock-screener {' '.join(args)} exited {code}")
    return "\n".join([f"$ stock-screener {' '.join(args)}", *lines, f"exit {code}"]) + "\n"


def _json(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=True, default=str) + "\n"


def _collect(paths: DigestPaths, env: DigestEnvironment, day: date, digest: _Digest) -> None:
    """Read everything the digest publishes. Called with the tick's lock held."""
    for args in READ_COMMANDS:
        digest.files[f"{'-'.join(args)}.txt"] = _command_output(args, paths, env, digest)

    noon = datetime(day.year, day.month, day.day, 12, tzinfo=tick.SESSION_ZONE)
    tick_log = tick.log_path(paths.log_dir, noon)
    if tick_log.is_file():
        digest.files["tick.log"] = tick_log.read_text(encoding="utf-8", errors="replace")
    else:
        digest.failures.append(f"no tick log for {day.isoformat()} at {tick_log}")

    root = paths.operations_root
    changed = [
        str(path.relative_to(root))
        for kind in RECORD_KINDS
        for path in changed_files(root, kind, day)
    ]
    digest.files["changed-files.txt"] = "".join(f"{name}\n" for name in changed)
    exports: tuple[tuple[str, Callable[[Path, date], Any]], ...] = (
        ("decisions.json", export_decisions),
        ("executions.json", export_executions),
        ("portfolio.json", export_portfolio),
    )
    for name, export in exports:
        try:
            digest.files[name] = _json(export(root, day))
        except Exception as exc:  # any reader refusal is a reported failure
            digest.failures.append(f"export of {name} failed: {type(exc).__name__}: {exc}")
    try:
        for name, content in export_reconciliations(root, day).items():
            digest.files[f"reconciliations/{name}"] = content
    except OSError as exc:
        digest.failures.append(f"export of reconciliations failed: {exc}")


def _write(paths: DigestPaths, day: date, digest: _Digest, redact: tick.Redactor) -> Path:
    """Replace the day's directory with the redacted digest and its checksums."""
    files = {name: redact(text).encode("utf-8") for name, text in digest.files.items()}
    if digest.failures:
        files["FAILURES.txt"] = redact("".join(f"{line}\n" for line in digest.failures)).encode()
    target = day_directory(paths.records, day)
    if target.exists():
        shutil.rmtree(target)
    for name, content in files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    (target / SUMS_NAME).write_text(sha256sums(files), encoding="utf-8")
    return target


def _publish(paths: DigestPaths, day: date, target: Path, log: tick.TickLog) -> None:
    """Commit the day's directory if it changed, then push."""
    relative = str(target.relative_to(paths.records))
    _git(paths.records, "add", "--all", "--", relative)
    staged = run_git(paths.records, "diff", "--cached", "--quiet", "--", relative)
    if staged.returncode == 0:
        log.line(f"nothing changed in {relative}; no commit")
    elif staged.returncode == 1:
        _git(paths.records, "commit", "--quiet", "-m", f"digest {day.isoformat()}", "--", relative)
        log.line(f"committed digest {day.isoformat()}")
    else:
        raise DigestError(f"git diff exited {staged.returncode}")
    # Pushed even when nothing was committed, so a push that failed yesterday
    # is retried by the next run rather than left behind.
    _git(paths.records, "push", "--quiet", "origin", "HEAD")
    log.line("pushed")


def _alert_message(day: date, failures: Sequence[str]) -> str:
    extra = f" (+{len(failures) - 1} more)" if len(failures) > 1 else ""
    text = " ".join(f"AlphaTrader digest {day.isoformat()}: FAILED: {failures[0]}{extra}".split())
    limit = tick.ALERT_MAX_CHARS
    return text if len(text) <= limit else text[: limit - 1] + "…"


def run_digest(paths: DigestPaths, env: DigestEnvironment) -> int:
    """Publish one day's digest.

    Args:
        paths: The files the digest uses.
        env: Its clock, command runner and alert sender.

    Returns:
        The exit code; see the module docstring.
    """
    redact = tick.Redactor(env.secrets or ())
    day = env.clock().astimezone(tick.SESSION_ZONE).date()
    log = tick.TickLog(digest_log_path(paths.log_dir, day), redact, env.clock)
    digest = _Digest()
    alert_command: tuple[str, ...] = ()
    code = EXIT_OK
    try:
        log.line(f"digest start for {day.isoformat()}")
        try:
            alert_command = tick.load_config(paths.config).alert_command
        except tick.ConfigError as exc:
            alert_command = tick.alert_command_of(paths.config)
            digest.failures.append(f"config {paths.config} refused: {exc}")
        if env.secrets is None:
            digest.failures.append(
                "the application's settings did not load, so their secrets cannot be kept "
                "out of the digest; nothing was published"
            )
            return EXIT_FAILED
        code = _run(paths, env, day, digest, redact, log)
        return code
    except Exception as exc:  # any surprise still ends as a logged, alerted failure
        digest.failures.append(f"the digest raised {type(exc).__name__}: {exc}")
        return EXIT_FAILED
    finally:
        for line in digest.failures:
            log.line(f"FAILED: {line}")
        if digest.failures:
            code = code or EXIT_FAILED
            message = redact(_alert_message(day, digest.failures))
            if alert_command:
                log.line(f"alert: {message}")
                log.line(env.send_alert(alert_command, message))
            else:
                log.line(f"alert (no alert_command configured): {message}")
        log.line(f"digest end, exit {code}")
        log.close()


def _run(
    paths: DigestPaths,
    env: DigestEnvironment,
    day: date,
    digest: _Digest,
    redact: tick.Redactor,
    log: tick.TickLog,
) -> int:
    """Check the clone, read under the lock, then write and publish."""
    try:
        _require_clone(paths)
    except DigestError as exc:
        digest.failures.append(str(exc))
        return EXIT_FAILED
    lock = _acquire(paths, env, log)
    if lock is None:
        digest.failures.append(
            f"a tick held {paths.lock} for {env.lock_wait:.0f}s; no digest was taken"
        )
        return EXIT_BUSY
    try:
        _collect(paths, env, day, digest)
    finally:
        lock.release()
    target = _write(paths, day, digest, redact)
    log.line(f"wrote {len(digest.files)} file(s) to {target}")
    try:
        _publish(paths, day, target, log)
    except DigestError as exc:
        digest.failures.append(str(exc))
    return EXIT_FAILED if digest.failures else EXIT_OK


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Publish a read-only digest of today's paper operations.",
    )
    repo = Path(__file__).resolve().parents[1]
    parser.add_argument(
        "--repo",
        type=Path,
        default=repo,
        help="repository root the commands run from (default: this script's repository)",
    )
    parser.add_argument(
        "--records",
        type=Path,
        required=True,
        help="the clone of the private records repository the digest is pushed from",
    )
    parser.add_argument(
        "--operations-root",
        type=Path,
        default=None,
        help="the runtime's operations root, read only (default: .operations in --repo)",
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
        help="the tick's log directory; the digest logs beside the tick",
    )
    parser.add_argument(
        "--lock-file",
        type=Path,
        default=None,
        help="the tick's lock file (default: tick.lock in --log-dir)",
    )
    parser.add_argument("--uv", default="uv", help="the uv executable used to run stock-screener")
    return parser.parse_args(argv)


def _secrets_or_none() -> tuple[str, ...] | None:
    """Read the secrets, or `None` when the settings do not load.

    The error itself is not printed, because pydantic echoes the offending
    input, which may be a credential. Only its type is.
    """
    try:
        return digest_secrets()
    except Exception as exc:  # reported by type only, never by text
        print(f"settings did not load ({type(exc).__name__}); see `uv run stock-screener --help`")
        return None


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and publish one digest.

    Args:
        argv: Arguments, without the program name. `None` reads `sys.argv`.

    Returns:
        The exit code.
    """
    import os

    args = _parse_args(argv)
    repo: Path = args.repo.resolve()
    # The application reads `.env` from the working directory, and the
    # commands run from the repository root, so the digest does too.
    os.chdir(repo)
    log_dir: Path = args.log_dir.expanduser()
    paths = DigestPaths(
        repo=repo,
        operations_root=(args.operations_root or repo / ".operations").expanduser(),
        records=args.records.expanduser(),
        config=args.config.expanduser(),
        log_dir=log_dir,
        lock=(args.lock_file or log_dir / "tick.lock").expanduser(),
        uv=args.uv,
    )
    env = DigestEnvironment(
        clock=lambda: datetime.now(UTC),
        run_command=lambda command, on_line: tick.run_streaming(command, on_line, repo),
        send_alert=tick.send_alert_command,
        secrets=_secrets_or_none(),
    )
    return run_digest(paths, env)


if __name__ == "__main__":
    raise SystemExit(main())
