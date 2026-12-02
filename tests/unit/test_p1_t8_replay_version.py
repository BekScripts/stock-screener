"""P1-T8 — every ledger replay on the runtime path names the binding's version.

`replay` defaults to `PORTFOLIO_ACCOUNTING_V1`, and the version is part of the
state fingerprint. A replay under `paper_runtime/` that omits it fingerprints the
book under V1 while the binding, the plan's label, the execution engine and fill
admission all say V2 — the same ledger then digests two ways. The integration
cycle catches that on the paths it drives; this reads the source, so a replay on
a path no test drives is caught too.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import stock_screener.paper_runtime as paper_runtime

pytestmark = pytest.mark.unit

RUNTIME = Path(paper_runtime.__file__).parent


def _replay_calls() -> list[tuple[str, ast.Call]]:
    """Every call to a function named `replay` in the runtime package."""
    calls: list[tuple[str, ast.Call]] = []
    for path in sorted(RUNTIME.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name == "replay":
                calls.append((f"{path.name}:{node.lineno}", node))
    return calls


def test_the_runtime_package_replays_a_ledger_somewhere() -> None:
    # Guards the next test against passing over nothing.
    assert len(_replay_calls()) >= 3


def test_every_runtime_replay_passes_the_bindings_accounting_version() -> None:
    unversioned = []
    for where, call in _replay_calls():
        version = next(
            (row.value for row in call.keywords if row.arg == "accounting_version"), None
        )
        if version is None or "accounting_engine_version" not in ast.unparse(version):
            unversioned.append(where)

    assert unversioned == []
