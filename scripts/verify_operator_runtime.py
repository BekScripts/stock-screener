# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Report what an operator's real paper runtime currently holds.

This is the operator-machine half of a proof that used to live in the test
suite. Six tests asserted things about the repository's own `.operations`
directory — the runtime is still bound to V1, no soak appeared, no deployment
artefact was written — and those assertions were true and unportable: a clean
checkout has no operator runtime, so in continuous integration they failed for
the one reason that proves nothing.

The software property moved to `tests/integration/test_p2_runtime_isolation.py`,
which proves portably that a deployment phase cannot reach a runtime root it was
not given. What remains here is the part that is genuinely about one machine:
*what does this operator's runtime actually hold right now.*

Read-only by construction. It opens no network connection, writes nothing, and
imports no module that mutates state. Run it before and after an operator action
to see what changed:

    uv run scripts/verify_operator_runtime.py
    uv run scripts/verify_operator_runtime.py --root /path/to/.operations
    uv run scripts/verify_operator_runtime.py --json

It is deliberately not part of `make check`: a gate that passes only on one
person's laptop is not a gate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

#: The operator artefacts a V3 or V4 deployment requires. Listed so their
#: absence is reported as the expected state of a runtime that has not been
#: revised, rather than looking like a missing file.
DEPLOYMENT_ARTEFACTS: tuple[str, ...] = (
    "risk_policy.json",
    "symbol_mapping.json",
    "deployment_universe.json",
    "deployment_capability.json",
    "strategy_authorization.json",
    "account_identity.json",
)


def survey(root: Path) -> dict[str, Any]:
    """Describe a runtime root without changing it.

    Args:
        root: The operations root, typically `.operations`.

    Returns:
        What it holds: the active binding contract and strategy, whether a
        supersession chain exists, which operator artefacts are present, the
        soak directories, and a digest of every file so two runs can be
        compared exactly.
    """
    if not root.exists():
        return {"root": str(root), "present": False}

    binding_path = root / "runtime" / "binding.json"
    binding: dict[str, Any] = {}
    if binding_path.exists():
        binding = json.loads(binding_path.read_text(encoding="utf-8"))

    chain = root / "runtime" / "bindings"
    supersessions = sorted(path.name for path in chain.glob("*.json")) if chain.exists() else []
    soak = root / "soak"
    soaks = sorted(path.name for path in soak.iterdir()) if soak.exists() else []
    return {
        "root": str(root),
        "present": True,
        "origin_binding_version": binding.get("version", ""),
        "origin_binding_fingerprint": binding.get("binding_fingerprint", ""),
        "origin_strategy_version": binding.get("strategy_version", ""),
        "origin_account_binding_fingerprint": binding.get("account_binding_fingerprint", ""),
        "accounting_generation": binding.get("accounting_generation", ""),
        "bootstrap_epoch": binding.get("bootstrap_epoch", ""),
        "supersessions": supersessions,
        "deployment_artefacts_present": [
            name for name in DEPLOYMENT_ARTEFACTS if (root / "runtime" / name).exists()
        ],
        "soak_directories": soaks,
        "files": {
            str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob("*"))
            if path.is_file()
        },
    }


def render(report: dict[str, Any]) -> str:
    """Render a survey for a terminal.

    Args:
        report: What `survey` returned.

    Returns:
        The text. Carries no credential and no account number — the account
        appears as its fingerprint, which is what the runtime records.
    """
    if not report["present"]:
        return f"  no operator runtime at {report['root']}\n  nothing to report"
    lines = [
        f"  root                      : {report['root']}",
        f"  origin binding            : {report['origin_binding_version']}",
        f"  origin fingerprint        : {report['origin_binding_fingerprint'][:32]}…",
        f"  origin strategy           : {report['origin_strategy_version']}",
        f"  account binding           : {report['origin_account_binding_fingerprint'][:24]}…",
        f"  accounting generation     : {report['accounting_generation']}",
        f"  bootstrap epoch           : {report['bootstrap_epoch']}",
        f"  supersessions             : {len(report['supersessions'])}",
        f"  deployment artefacts      : {report['deployment_artefacts_present'] or 'none'}",
        f"  soak directories          : {report['soak_directories'] or 'none'}",
        f"  files                     : {len(report['files'])}",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Survey an operator runtime and print what it holds.

    Args:
        argv: Command-line arguments. `None` reads `sys.argv`.

    Returns:
        `0` always when the survey completed, including for a root that does
        not exist — absence is a finding, not a failure, and this script
        reports rather than judges.
    """
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(".operations"),
        help="the operations root to survey (default: .operations)",
    )
    parser.add_argument(
        "--json", action="store_true", help="emit the full survey, including file digests"
    )
    args = parser.parse_args(argv)

    report = survey(args.root)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print("")
        print(render(report))
        print("")
    return 0


if __name__ == "__main__":
    sys.exit(main())
