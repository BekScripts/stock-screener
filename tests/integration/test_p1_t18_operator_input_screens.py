"""P1-T18 (F-7) — the screens read before arming check the inputs at their pins.

P1-T12 pinned the risk policy at composition, so a V4 runtime whose
`risk_policy.json` is not the bound one refuses to run. `paper-ops
runtime-status` and the deployment install's runtime summary still asked
`operator_input_status` for presence only, so both said `COMPLETE` while
composition refused. These tests tamper an installed V4 runtime the way a hand
edit would and read both screens.

The V4 runtime is built by the production chain, as in P1-T12: P1-T3 stages a
temporary V1 runtime's deployment from recorded venue evidence, P1-T11 grants
it, and `paper-ops deployment-install --confirm` installs it through Typer's
runner. The seams replaced are the settings and the git commit. Nothing reaches
a network, a real runtime root or a research database.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from stock_screener.execution.external import (
    BrokerCapabilities,
    BrokerEnvironment,
    ExternalBrokerAccountBinding,
    ExternalBrokerAccountIdentity,
    account_fingerprint,
    prove_paper_environment,
)
from stock_screener.paper_operations import ArmingStore
from stock_screener.paper_runtime import (
    RUNTIME_BINDING_V4_VERSION,
    VenueEvidence,
    active_binding,
    draft_grant,
    fractionable_universe,
    mapping_from_evidence,
    stage_deployment,
    write_grant,
)
from stock_screener.paper_runtime.deployment_install import runtime_survey_lines
from stock_screener.paper_runtime.deployment_plan import (
    REVIEWED_DEPLOYMENT_UNIVERSE,
    REVIEWED_INSTRUMENT_MAPPING,
    REVIEWED_RISK_POLICY,
    REVIEWED_STRATEGY_AUTHORIZATION,
    SOURCE_UNIVERSE,
)

pytestmark = pytest.mark.integration

REPO_REVIEWED = Path(__file__).resolve().parents[2] / "docs" / "reference" / "deployment"
PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
AS_OF = "2026-08-26"
STAGED_AT = "2026-12-02T14:00:00+00:00"
GRANTED_AT = "2026-12-03T15:30:00+00:00"
COMPANIES: dict[int, str] = {1: "AAA", 2: "BBB", 3: "CCC", 4: "DDD"}
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def asset(symbol: str, **overrides: Any) -> dict[str, Any]:
    """One Alpaca asset payload."""
    body: dict[str, Any] = {
        "id": f"asset-{symbol.lower()}",
        "symbol": symbol,
        "class": "us_equity",
        "exchange": "NASDAQ",
        "status": "active",
        "tradable": True,
        "fractionable": True,
    }
    body.update(overrides)
    return body


ASSETS: list[dict[str, Any]] = [
    asset("AAA"),
    asset("BBB"),
    asset("CCC", fractionable=False),
    asset("DDD", tradable=False),
]


@dataclass
class FakeSettings:
    """Typed settings, as the CLI reads them. No environment is touched."""

    database_url: str = "sqlite:///:memory:"
    alpaca_paper_base_url: str = PAPER
    alpaca_paper_account_id: str = ACCOUNT_ID
    alpaca_paper_key_id: Any = None
    alpaca_paper_secret_key: Any = None

    def __post_init__(self) -> None:
        """Attach masked test credentials."""
        self.alpaca_paper_key_id = SecretStr("PKTESTKEY01")
        self.alpaca_paper_secret_key = SecretStr("not-a-real-secret")


def venue() -> VenueEvidence:
    """What the venue answered, as `read_venue` would have recorded it."""
    return VenueEvidence(
        assets={row["symbol"]: row for row in ASSETS},
        assets_fingerprint="a" * 64,
        assets_received_at=STAGED_AT,
        assets_request_id="req-assets",
        account_fingerprint="c" * 64,
        account_received_at=STAGED_AT,
        account_request_id="req-account",
        account_identity=ExternalBrokerAccountIdentity(
            provider="ALPACA",
            environment=BrokerEnvironment.PAPER,
            account_fingerprint_hex=account_fingerprint(ACCOUNT_ID),
        ),
        venue_binding_fingerprint=ExternalBrokerAccountBinding.paper(
            provider="ALPACA",
            account_id=ACCOUNT_ID,
            proof=prove_paper_environment(
                environment=BrokerEnvironment.PAPER, base_url=PAPER, key_id="PKTESTKEY01"
            ),
            capabilities=BrokerCapabilities(fractional_quantities=True),
        ).binding_fingerprint(),
    )


def reviewed_directory(path: Path) -> Path:
    """The reviewed set: the repository's policy and grant, and a mapping and
    universe built with the production builders."""
    path.mkdir(parents=True)
    for name in (REVIEWED_RISK_POLICY, REVIEWED_STRATEGY_AUTHORIZATION):
        shutil.copyfile(REPO_REVIEWED / name, path / name)
    mapping = mapping_from_evidence(
        identities=COMPANIES,
        provider_assets={row["symbol"]: row for row in ASSETS},
        universe=SOURCE_UNIVERSE,
        universe_as_of=AS_OF,
        evidence_at="2026-10-12T13:04:37+00:00",
        provider_evidence_fingerprint="b" * 64,
    )
    summary = {key: value for key, value in mapping.as_json().items() if key != "records"}
    summary["non_routable_records"] = [row.body() for row in mapping.records if not row.routable]
    summary["routable_sample"] = [row.body() for row in mapping.routable()[:2]]
    (path / REVIEWED_INSTRUMENT_MAPPING).write_text(json.dumps(summary), encoding="utf-8")
    (path / REVIEWED_DEPLOYMENT_UNIVERSE).write_text(
        json.dumps(fractionable_universe(mapping).as_json()), encoding="utf-8"
    )
    return path


@pytest.fixture
def installed(paper_runtime: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """A V1 runtime staged, granted and installed to V4 by the production chain."""
    from typer.testing import CliRunner

    import stock_screener.cli as module
    from stock_screener.cli import app

    monkeypatch.setattr(module, "_bootstrap", lambda: FakeSettings())
    monkeypatch.setattr(module, "_git_commit", lambda: "3e254a2")
    monkeypatch.chdir(tmp_path)  # `_operations_root()` is ./.operations
    ArmingStore(paper_runtime.root).disarm(clock=paper_runtime.clock, reason="install")
    staging = tmp_path / "staging"
    stage_deployment(
        root=paper_runtime.root,
        out=staging,
        venue=venue(),
        identities=COMPANIES,
        universe_as_of=AS_OF,
        reviewed_dir=reviewed_directory(tmp_path / "reviewed"),
        code_commit="3e254a2",
        now=STAGED_AT,
    )
    write_grant(
        draft_grant(
            root=paper_runtime.root,
            staging=staging,
            approved_by="test owner",
            code_commit="3e254a2",
            now=GRANTED_AT,
        )
    )
    result = CliRunner().invoke(
        app, ["paper-ops", "deployment-install", "--from", str(staging), "--confirm"]
    )
    assert result.exit_code == 0, result.output
    assert active_binding(paper_runtime.root).version == RUNTIME_BINDING_V4_VERSION
    return paper_runtime


def edit(root: Path, name: str, **changes: Any) -> None:
    """Change fields of an installed runtime artefact, as a hand edit would."""
    path = root / "runtime" / name
    body = json.loads(path.read_text(encoding="utf-8"))
    body.update(changes)
    path.write_text(json.dumps(body, indent=2), encoding="utf-8")


def runtime_status() -> str:
    """The real `paper-ops runtime-status` output, styling stripped."""
    from typer.testing import CliRunner

    from stock_screener.cli import app

    result = CliRunner().invoke(app, ["paper-ops", "runtime-status"])
    assert result.exit_code == 0, result.output
    return ANSI.sub("", result.output)


def operator_inputs_line(lines: list[str]) -> str:
    """The `operator inputs` row of a screen."""
    return next(line for line in lines if line.strip().startswith("operator inputs"))


# --------------------------------------------------------------------------- #
# AC1 — runtime-status
# --------------------------------------------------------------------------- #


def test_runtime_status_reports_a_tampered_risk_policy_refused_at_its_pin(
    installed: Any,
) -> None:
    edit(installed.root, "risk_policy.json", max_position_weight=0.03)

    line = operator_inputs_line(runtime_status().splitlines())

    assert "REFUSED AT PIN ['RISK_POLICY']" in line
    assert "COMPLETE" not in line


def test_runtime_status_names_the_code_composition_refuses_with(installed: Any) -> None:
    edit(installed.root, "risk_policy.json", max_position_weight=0.03)

    output = runtime_status()

    assert "RISK_POLICY: RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH" in output


def test_runtime_status_reports_the_bound_risk_policy_complete(installed: Any) -> None:
    line = operator_inputs_line(runtime_status().splitlines())

    assert line.split(":", 1)[1].strip() == "COMPLETE"


# --------------------------------------------------------------------------- #
# AC1 — the install's runtime summary
# --------------------------------------------------------------------------- #


def test_the_install_summary_reports_a_tampered_risk_policy_refused_at_its_pin(
    installed: Any,
) -> None:
    edit(installed.root, "risk_policy.json", max_position_weight=0.03)

    lines = list(runtime_survey_lines(installed.root))

    assert "REFUSED AT PIN ['RISK_POLICY']" in operator_inputs_line(lines)
    assert any("RISK_POLICY: RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH" in row for row in lines)


def test_the_install_summary_reports_the_bound_risk_policy_complete(installed: Any) -> None:
    line = operator_inputs_line(list(runtime_survey_lines(installed.root)))

    assert line.split(":", 1)[1].strip() == "COMPLETE"


def test_the_install_summary_reports_a_tampered_mapping_the_same_way(installed: Any) -> None:
    edit(
        installed.root,
        "symbol_mapping.json",
        symbols=[{"kind": "COMPANY", "identity_id": 1, "symbol": "ZZZ", "fractionable": True}],
    )

    line = operator_inputs_line(list(runtime_survey_lines(installed.root)))

    assert "REFUSED AT PIN ['SYMBOL_MAPPING']" in line
