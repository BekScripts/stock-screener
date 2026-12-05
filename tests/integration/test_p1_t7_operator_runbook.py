"""P1-T7 — the operator runbook names every halt reason, and only real commands.

The runbook (`docs/how-to/operate-paper-trading.md`) is read by the owner under
time pressure, so two things about it are checked rather than trusted:

- every reason code that can halt a run, refuse a command or be recorded on a
  kill or an incident is collected from the code, and each must appear in the
  runbook as a table row with a meaning and a first action. A code added later
  without a row fails here, which is the point;
- every `stock-screener` and tick command the runbook shows must exist, with
  every option it shows, according to the command's own `--help` output.

Integration rather than unit: both read files from the repository.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import typer.main
from typer.testing import CliRunner

from stock_screener.cli import app
from stock_screener.paper_operations.errors import OPERATIONS_ERROR_CODES
from stock_screener.paper_operations.health import REQUIRED_HEALTH_CHECKS
from stock_screener.paper_operations.kill_switch import CRITICAL_AUTO_KILL_REASONS
from stock_screener.paper_runtime import errors as runtime_errors
from stock_screener.strategies import errors as strategy_errors

if TYPE_CHECKING:
    from types import ModuleType

REPO = Path(__file__).resolve().parents[2]
RUNBOOK = REPO / "docs" / "how-to" / "operate-paper-trading.md"
SOURCE = REPO / "src" / "stock_screener"
TICK = REPO / "scripts" / "alphatrader_tick.py"

#: The shape of a reason code: what every code class and literal uses.
CODE_SHAPE = re.compile(r"^[A-Z][A-Z0-9_]+$")

#: A table row whose first cell is one backticked code or check name.
TABLE_ROW = re.compile(r"^\|\s*`([A-Z][A-Z0-9_]+)`\s*\|(.*)\|\s*$")

#: A fenced shell block, which may be indented inside a list item.
SHELL_BLOCK = re.compile(r"^[ \t]*```(?:bash|sh)[ \t]*\n(.*?)^[ \t]*```", re.DOTALL | re.MULTILINE)

#: An inline code span.
INLINE_CODE = re.compile(r"`([^`\n]+)`")

ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _class_codes(cls: type) -> set[str]:
    """Every string a code class declares."""
    return {
        value
        for name, value in vars(cls).items()
        if not name.startswith("_") and isinstance(value, str) and CODE_SHAPE.match(value)
    }


def _source_files() -> list[Path]:
    """The modules that record kills and incidents or refuse a run."""
    return [
        *sorted((SOURCE / "paper_operations").glob("*.py")),
        *sorted((SOURCE / "paper_runtime").glob("*.py")),
        SOURCE / "cli.py",
    ]


def _module_string_constants(tree: ast.Module) -> dict[str, str]:
    """A module's top-level `NAME = "text"` assignments, annotated or not."""
    constants: dict[str, str] = {}
    for node in tree.body:
        target: ast.expr | None = None
        value: ast.expr | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign):
            target, value = node.target, node.value
        if (
            isinstance(target, ast.Name)
            and isinstance(value, ast.Constant)
            and isinstance(value.value, str)
        ):
            constants[target.id] = value.value
    return constants


def _literal_reason_codes() -> set[str]:
    """Every code literal a kill or an incident is recorded with.

    Collected from the syntax tree: any code-shaped string inside a
    `reason_code=` argument, and any `reason_code` parameter's default. That
    covers the operator's own reasons (`OPERATOR_KILL`), the health checks' two
    literal codes and the drill and cancellation reasons, without a list kept by
    hand.
    """
    found: set[str] = set()
    for path in _source_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        constants = _module_string_constants(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == "reason_code":
                found |= {
                    leaf.value
                    for leaf in ast.walk(node.value)
                    if isinstance(leaf, ast.Constant)
                    and isinstance(leaf.value, str)
                    and CODE_SHAPE.match(leaf.value)
                }
                # A code passed by name, such as `reason_code=OPERATOR_RESUMED`.
                found |= {
                    constants[leaf.id]
                    for leaf in ast.walk(node.value)
                    if isinstance(leaf, ast.Name)
                    and leaf.id in constants
                    and CODE_SHAPE.match(constants[leaf.id])
                }
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                arguments = node.args
                positional = arguments.args[len(arguments.args) - len(arguments.defaults) :]
                pairs = [
                    *zip(positional, arguments.defaults, strict=True),
                    *zip(arguments.kwonlyargs, arguments.kw_defaults, strict=True),
                ]
                found |= {
                    default.value
                    for argument, default in pairs
                    if argument.arg == "reason_code"
                    and isinstance(default, ast.Constant)
                    and isinstance(default.value, str)
                    and CODE_SHAPE.match(default.value)
                }
    return found


def _execution_codes_the_runtime_raises() -> set[str]:
    """Execution-engine codes `paper_runtime` raises itself (`ExecCode.<NAME>`)."""
    found: set[str] = set()
    for path in sorted((SOURCE / "paper_runtime").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "ExecCode"
            ):
                found.add(node.attr)
    return found


def halt_and_incident_codes() -> set[str]:
    """Every reason code that can halt a run or be recorded on a kill or incident."""
    return (
        set(OPERATIONS_ERROR_CODES)
        | _class_codes(runtime_errors.Code)
        | _class_codes(strategy_errors.Code)
        | set(CRITICAL_AUTO_KILL_REASONS)
        | _literal_reason_codes()
        | _execution_codes_the_runtime_raises()
    )


CODES = sorted(halt_and_incident_codes())


def _runbook() -> str:
    return RUNBOOK.read_text(encoding="utf-8")


def _rows(text: str) -> dict[str, list[str]]:
    """Map each table row's first-cell name to its other cells."""
    rows: dict[str, list[str]] = {}
    for line in text.splitlines():
        match = TABLE_ROW.match(line.strip())
        if match:
            rows[match.group(1)] = [cell.strip() for cell in match.group(2).split("|")]
    return rows


def _reason_code_section() -> str:
    text = _runbook()
    _, marker, section = text.partition("\n## Reason codes\n")
    assert marker, "the runbook has no '## Reason codes' section"
    return section


def _shell_lines() -> list[str]:
    """Every logical line of every shell block, continuations joined."""
    lines: list[str] = []
    for block in SHELL_BLOCK.findall(_runbook()):
        pending = ""
        for raw in block.splitlines():
            line = raw.strip()
            if line.endswith("\\"):
                pending += line[:-1] + " "
                continue
            lines.append(pending + line)
            pending = ""
    return [line for line in lines if line]


def _cli_argv(tokens: list[str]) -> tuple[str, ...] | None:
    """The arguments after `stock-screener`, or None if this is not one."""
    if "stock-screener" not in tokens:
        return None
    return tuple(tokens[tokens.index("stock-screener") + 1 :])


def documented_cli_commands() -> list[tuple[str, ...]]:
    """Every `stock-screener` invocation the runbook shows.

    From shell blocks, and from inline code that names a `paper-ops` or
    `prospective` command or `run-daily`, so a command named in a table row is
    checked as well as one in a block.
    """
    found: list[tuple[str, ...]] = []
    for line in _shell_lines():
        argv = _cli_argv(shlex.split(line, comments=True))
        if argv is not None:
            found.append(argv)
    for span in INLINE_CODE.findall(_runbook()):
        if span.startswith(("paper-ops ", "prospective ")) or span == "run-daily":
            found.append(tuple(shlex.split(span.replace("...", "x"))))
    return sorted(set(found))


def documented_tick_commands() -> list[tuple[str, ...]]:
    """Every invocation of the tick script the runbook shows."""
    found: list[tuple[str, ...]] = []
    for line in _shell_lines():
        tokens = shlex.split(line, comments=True)
        if "scripts/alphatrader_tick.py" in tokens:
            found.append(tuple(tokens[tokens.index("scripts/alphatrader_tick.py") + 1 :]))
    return found


def _subcommands(command: object) -> dict[str, object] | None:
    """A group's subcommands, or None for a leaf command.

    Read by attribute rather than by `isinstance`: Typer ships its own copy of
    Click, so its groups are not instances of the `click` package's `Group`.
    """
    commands = getattr(command, "commands", None)
    return commands if isinstance(commands, dict) else None


def _resolve(argv: tuple[str, ...]) -> tuple[list[str], list[str]]:
    """Walk the CLI's command tree: the command path, then the options shown."""
    command: object = typer.main.get_command(app)
    path: list[str] = []
    rest = list(argv)
    while (group := _subcommands(command)) is not None and rest and not rest[0].startswith("-"):
        sub = group.get(rest[0])
        assert sub is not None, f"`stock-screener {' '.join(argv)}`: no command {rest[0]!r}"
        path.append(rest.pop(0))
        command = sub
    assert _subcommands(command) is None, (
        f"`stock-screener {' '.join(argv)}` names a group, not a command"
    )
    options = [token.split("=", 1)[0] for token in rest if token.startswith("--")]
    return path, options


def _help(path: list[str]) -> str:
    result = CliRunner().invoke(app, [*path, "--help"], env={"COLUMNS": "250"})
    assert result.exit_code == 0, result.output
    return ANSI.sub("", result.output)


def _load_tick() -> ModuleType:
    if "alphatrader_tick" in sys.modules:
        return sys.modules["alphatrader_tick"]
    spec = importlib.util.spec_from_file_location("alphatrader_tick", TICK)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["alphatrader_tick"] = module
    spec.loader.exec_module(module)
    return module


# -- every halt and incident reason ---------------------------------------


@pytest.mark.integration
def test_the_collected_codes_span_every_source() -> None:
    # A collector that silently found nothing would make every check below
    # pass over an empty list; one known code from each source proves it read.
    assert {
        "PAPER_OPERATIONS_KILLED",  # paper_operations.errors
        "CALENDAR_EXHAUSTED",  # paper_runtime.errors
        "STRATEGY_NO_EXECUTION_SESSION",  # strategies.errors
        "DUPLICATE_ACCOUNTING_FILL",  # the critical kill set
        "OPERATOR_KILL",  # a literal reason the CLI kills with
        "OPERATOR_RESUMED",  # a reason passed by name, the operator's resume
        "BROKER_ACCOUNT_MISMATCH",  # a literal reason a health check records
        "EXECUTION_JOURNAL_TRUNCATION_DETECTED",  # an execution code the runtime raises
    } <= set(CODES)


@pytest.mark.integration
@pytest.mark.parametrize("code", CODES)
def test_every_halt_and_incident_reason_has_a_meaning_and_a_first_action(code: str) -> None:
    rows = _rows(_reason_code_section())

    assert code in rows, f"{code} is not a row in the runbook's Reason codes section"
    meaning, *rest = rows[code]
    assert meaning, f"{code} has no meaning"
    assert rest, f"{code} has no first action"
    assert rest[0], f"{code} has an empty first action"


@pytest.mark.integration
@pytest.mark.parametrize("check", REQUIRED_HEALTH_CHECKS)
def test_every_required_health_check_is_explained(check: str) -> None:
    rows = _rows(_reason_code_section())

    assert check in rows, f"health check {check} is not a row in the runbook"
    assert all(rows[check]), f"health check {check} has an empty cell"


@pytest.mark.integration
def test_the_reason_code_tables_name_no_code_the_code_does_not_have() -> None:
    known = set(CODES) | set(REQUIRED_HEALTH_CHECKS)

    invented = sorted(set(_rows(_reason_code_section())) - known)

    assert invented == []


# -- every command shown exists ---------------------------------------------


CLI_COMMANDS = documented_cli_commands()


@pytest.mark.integration
def test_the_runbook_shows_the_commands_an_operator_needs() -> None:
    paths = {tuple(_resolve(argv)[0]) for argv in CLI_COMMANDS}

    assert {
        ("paper-ops", "status"),
        ("paper-ops", "runtime-status"),
        ("paper-ops", "show-incidents"),
        ("paper-ops", "kill"),
        ("paper-ops", "pause"),
        ("paper-ops", "disarm"),
        ("paper-ops", "arm"),
        ("paper-ops", "resume"),
        ("paper-ops", "incident", "acknowledge"),
        ("paper-ops", "incident", "resolve"),
        ("prospective", "seal-predecision"),
        ("prospective", "capture-decision"),
        ("prospective", "capture-execution-reference"),
    } <= paths


@pytest.mark.integration
@pytest.mark.parametrize("argv", CLI_COMMANDS, ids=" ".join)
def test_every_cli_command_shown_exists_with_the_options_shown(argv: tuple[str, ...]) -> None:
    path, options = _resolve(argv)

    shown = _help(path)

    missing = [option for option in options if option not in shown]
    assert missing == [], f"`stock-screener {' '.join(argv)}`: help does not list {missing}"


@pytest.mark.integration
def test_every_tick_command_shown_uses_options_the_tick_accepts(
    capsys: pytest.CaptureFixture[str],
) -> None:
    tick = _load_tick()
    invocations = documented_tick_commands()
    assert invocations, "the runbook shows no tick command"

    with pytest.raises(SystemExit, match="0"):
        tick._parse_args(["--help"])
    shown = capsys.readouterr().out

    for argv in invocations:
        options = [token.split("=", 1)[0] for token in argv if token.startswith("--")]
        missing = [option for option in options if option not in shown]
        assert missing == [], f"tick {' '.join(argv)}: --help does not list {missing}"


# -- linked where the owner will find it ------------------------------------


@pytest.mark.integration
def test_the_runbook_is_in_the_navigation_and_linked_from_project_state() -> None:
    navigation = (REPO / "mkdocs.yml").read_text(encoding="utf-8")
    state = (REPO / "docs" / "reference" / "PROJECT_STATE.md").read_text(encoding="utf-8")

    assert "how-to/operate-paper-trading.md" in navigation
    assert "../how-to/operate-paper-trading.md" in state
