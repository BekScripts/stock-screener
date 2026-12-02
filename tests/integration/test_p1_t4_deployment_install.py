"""P1-T4 — `paper-ops deployment-install` installs a reviewed staging directory.

Each test bootstraps a temporary V1 runtime, stages a deployment for it with
P1-T3's real `stage_deployment` (the venue's answer supplied as evidence, so no
network is involved), issues a grant for the staged universe the way P1-T11
will, and drives the real command through Typer's runner.

The seams replaced are the settings and the git commit. Nothing reaches a
network, a real runtime root or a research database.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import inspect
import json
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
from stock_screener.paper_operations import ArmingStore, RunLeaseStore
from stock_screener.paper_runtime import (
    DEPLOYMENT_UNIVERSE_VERSION,
    RUNTIME_BINDING_V4_VERSION,
    RuntimeBindingHistory,
    VenueEvidence,
    active_binding,
    deployment_capability,
    fractionable_universe,
    mapping_from_evidence,
    operator_input_status,
    paper_risk_policy_v2,
    read_deployment_universe,
    read_strategy_authorization,
    revise_deployment,
    stage_deployment,
    write_deployment_capability,
    write_risk_policy,
    write_strategy_authorization,
)
from stock_screener.paper_runtime.deployment_plan import (
    REVIEWED_DEPLOYMENT_UNIVERSE,
    REVIEWED_INSTRUMENT_MAPPING,
    REVIEWED_RISK_POLICY,
    REVIEWED_STRATEGY_AUTHORIZATION,
    SOURCE_UNIVERSE,
)
from stock_screener.strategies import StrategyDeploymentAuthorizationV2

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
REPO_REVIEWED = REPO_ROOT / "docs" / "reference" / "deployment"
PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
OTHER_ACCOUNT_ID = "paper-account-9"
AS_OF = "2026-08-26"
STAGED_AT = "2026-12-02T14:00:00+00:00"
RESTAGED_AT = "2026-12-09T14:00:00+00:00"
DECISION_NOW = "2026-10-30T20:00:30+00:00"

#: The candidates, and the venue's answer for each: CCC whole-share only, DDD
#: not tradable, so the universe is AAA and BBB.
COMPANIES: dict[int, str] = {1: "AAA", 2: "BBB", 3: "CCC", 4: "DDD"}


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


# --------------------------------------------------------------------------- #
# harness
# --------------------------------------------------------------------------- #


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


def identity(account_id: str = ACCOUNT_ID) -> ExternalBrokerAccountIdentity:
    """The account identity of a paper account."""
    return ExternalBrokerAccountIdentity(
        provider="ALPACA",
        environment=BrokerEnvironment.PAPER,
        account_fingerprint_hex=account_fingerprint(account_id),
    )


def venue_binding_digest(account_id: str) -> str:
    """The venue binding digest a paper account is read through."""
    return ExternalBrokerAccountBinding.paper(
        provider="ALPACA",
        account_id=account_id,
        proof=prove_paper_environment(
            environment=BrokerEnvironment.PAPER, base_url=PAPER, key_id="PKTESTKEY01"
        ),
        capabilities=BrokerCapabilities(fractional_quantities=True),
    ).binding_fingerprint()


def venue(*, read_at: str = STAGED_AT, account_id: str = ACCOUNT_ID) -> VenueEvidence:
    """What the venue answered, as `read_venue` would have recorded it."""
    return VenueEvidence(
        assets={row["symbol"]: row for row in ASSETS},
        assets_fingerprint="a" * 64,
        assets_received_at=read_at,
        assets_request_id="req-assets",
        account_fingerprint="c" * 64,
        account_received_at=read_at,
        account_request_id="req-account",
        account_identity=identity(account_id),
        venue_binding_fingerprint=venue_binding_digest(account_id),
    )


def reviewed_directory(path: Path) -> Path:
    """The reviewed set: the repository's policy and grant, and a mapping and
    universe built with the production builders."""
    if path.exists():
        return path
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


def stage(runtime: Any, out: Path, *, read_at: str = STAGED_AT, evidence: Any = None) -> Path:
    """Stage a deployment for a runtime with P1-T3's own function."""
    stage_deployment(
        root=runtime.root,
        out=out,
        venue=evidence if evidence is not None else venue(read_at=read_at),
        identities=COMPANIES,
        universe_as_of=AS_OF,
        reviewed_dir=reviewed_directory(out.parent / "reviewed"),
        code_commit="3e254a2",
        now=read_at,
    )
    return out


def restamp(out: Path, artefact: str, fingerprint: str | None = None) -> None:
    """Record a staged file's new digest in the manifest, as P1-T11 does."""
    path = out / "MANIFEST.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for row in manifest["files"]:
        if row["artefact"] == artefact:
            row["sha256"] = hashlib.sha256((out / row["path"]).read_bytes()).hexdigest()
            if fingerprint is not None:
                row["fingerprint"] = fingerprint
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def issue_grant(out: Path) -> StrategyDeploymentAuthorizationV2:
    """Grant the staged universe, standing in for P1-T11's command."""
    reviewed = read_strategy_authorization(out)
    universe = read_deployment_universe(out)
    grant = StrategyDeploymentAuthorizationV2(
        authorization_id="TEST_GRANT_FOR_THE_STAGED_UNIVERSE",
        strategy_id=reviewed.strategy_id,
        strategy_version=reviewed.strategy_version,
        strategy_fingerprint=reviewed.strategy_fingerprint,
        deployment_universe_version=DEPLOYMENT_UNIVERSE_VERSION,
        deployment_universe_fingerprint=universe.fingerprint(),
        code_commit="3e254a2",
        created_at=STAGED_AT,
        approved_by="test owner",
        supersedes=reviewed.fingerprint(),
    )
    write_strategy_authorization(out, grant)
    restamp(out, "STRATEGY_AUTHORIZATION", grant.fingerprint())
    return grant


def disarm(runtime: Any) -> None:
    """Withdraw the fixture's operating grant, as an owner would first."""
    ArmingStore(runtime.root).disarm(clock=runtime.clock, reason="install a deployment")


def tree_digest(root: Path) -> str:
    """A digest of every file's path and bytes under a directory."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


@dataclass
class Run:
    """What one `deployment-install` invocation printed."""

    exit_code: int
    output: str


@pytest.fixture
def cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The CLI, wired to temporary state."""
    import stock_screener.cli as module

    monkeypatch.setattr(module, "_bootstrap", lambda: FakeSettings())
    monkeypatch.setattr(module, "_git_commit", lambda: "3e254a2")
    monkeypatch.chdir(tmp_path)  # `_operations_root()` is ./.operations


@pytest.fixture
def staged(paper_runtime: Any, tmp_path: Path, cli: None) -> Path:
    """A disarmed V1 runtime and a staging directory whose grant covers it."""
    disarm(paper_runtime)
    out = stage(paper_runtime, tmp_path / "staging")
    issue_grant(out)
    return out


def install(staging: Path, *extra: str) -> Run:
    """Invoke the real `paper-ops deployment-install`."""
    from typer.testing import CliRunner

    from stock_screener.cli import app

    result = CliRunner().invoke(
        app, ["paper-ops", "deployment-install", "--from", str(staging), *extra]
    )
    return Run(exit_code=result.exit_code, output=result.output)


def readiness(runtime: Any) -> dict[str, Any]:
    """The production composition's own verdict on the root, with no network."""
    from stock_screener.paper_operations import OperationsMode
    from stock_screener.paper_runtime.composition import composition_readiness

    runtime.clock.set(DECISION_NOW)
    slot = runtime.schedule.slot_for(DECISION_NOW)
    assert slot is not None
    return composition_readiness(
        settings=FakeSettings(),
        root=runtime.root,
        binding=active_binding(runtime.root),
        slot=slot,
        schedule=runtime.schedule,
        calendar=runtime.calendar,
        mode=OperationsMode.EXTERNAL_PAPER,
        clock=runtime.clock,
        code_commit="3e254a2",
    )


def manifest(out: Path) -> dict[str, Any]:
    """The staging manifest."""
    body: dict[str, Any] = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    return body


# --------------------------------------------------------------------------- #
# AC1 — the plan changes nothing and names everything
# --------------------------------------------------------------------------- #


def test_without_confirm_nothing_on_disk_changes(paper_runtime: Any, staged: Path) -> None:
    root_before = tree_digest(paper_runtime.root)
    staging_before = tree_digest(staged)

    run = install(staged)

    assert run.exit_code == 0, run.output
    assert "PLAN ONLY. Nothing was changed" in run.output
    assert tree_digest(paper_runtime.root) == root_before
    assert tree_digest(staged) == staging_before


def test_the_plan_names_every_file_and_the_binding_transition(
    paper_runtime: Any, staged: Path
) -> None:
    run = install(staged)

    for name in (
        "symbol_mapping.json",
        "deployment_universe.json",
        "deployment_capability.json",
        "strategy_authorization.json",
        "account_identity.json",
        "risk_policy.json",
    ):
        assert f"runtime/{name}" in run.output
    predecessor = paper_runtime.binding.fingerprint()[:16]
    assert f"from               : PAPER_OPERATIONS_RUNTIME_BINDING_V1 {predecessor}" in run.output
    assert f"to                 : {RUNTIME_BINDING_V4_VERSION}, directly; no V2 or V3" in run.output
    assert "ALPHATRADER_COMPOUNDER_MONTHLY_V1 -> ALPHATRADER_COMPOUNDER_MONTHLY_V2" in run.output


def test_the_plan_lists_the_risk_policy_last(staged: Path) -> None:
    run = install(staged)

    order = [
        line.split()[1]
        for line in run.output.splitlines()
        if line.strip()[:2] in {f"{n}." for n in range(1, 7)}
    ]
    assert order == [
        "runtime/symbol_mapping.json",
        "runtime/deployment_universe.json",
        "runtime/deployment_capability.json",
        "runtime/strategy_authorization.json",
        "runtime/account_identity.json",
        "runtime/risk_policy.json",
    ]


# --------------------------------------------------------------------------- #
# AC2 — V1 to V4 directly, all six artefacts, the account digest carried
# --------------------------------------------------------------------------- #


def test_confirm_installs_all_six_artefacts_byte_for_byte(paper_runtime: Any, staged: Path) -> None:
    run = install(staged, "--confirm")

    assert run.exit_code == 0, run.output
    for row in manifest(staged)["files"]:
        if row["path"].startswith("runtime/"):
            installed = paper_runtime.root / row["path"]
            assert hashlib.sha256(installed.read_bytes()).hexdigest() == row["sha256"], row["path"]


def test_the_binding_is_v4_and_supersedes_v1_directly(paper_runtime: Any, staged: Path) -> None:
    install(staged, "--confirm")

    binding = active_binding(paper_runtime.root)
    records = RuntimeBindingHistory(paper_runtime.root).records()
    assert binding.version == RUNTIME_BINDING_V4_VERSION
    assert binding.predecessor_fingerprint == paper_runtime.binding.fingerprint()
    assert [row.binding.version for row in records] == [RUNTIME_BINDING_V4_VERSION]


def test_the_v4_account_binding_is_the_v1_bindings_unchanged(
    paper_runtime: Any, staged: Path
) -> None:
    install(staged, "--confirm")

    binding = active_binding(paper_runtime.root)
    assert binding.account_binding_fingerprint == paper_runtime.binding.account_binding_fingerprint
    assert binding.account_identity_fingerprint == identity().fingerprint()


def test_operator_input_status_reports_complete(paper_runtime: Any, staged: Path) -> None:
    install(staged, "--confirm")

    status = operator_input_status(paper_runtime.root, binding_version=RUNTIME_BINDING_V4_VERSION)
    assert status.complete, status.missing


def test_the_binding_history_chain_verifies(paper_runtime: Any, staged: Path) -> None:
    install(staged, "--confirm")

    report = RuntimeBindingHistory(paper_runtime.root).verify()
    assert report["records"] == 1
    assert report["anchored_sequence"] == 1
    assert report["chain_verified"] is True
    assert report["anchor_verified"] is True


def test_the_strategy_moves_to_v2_under_the_staged_grant(paper_runtime: Any, staged: Path) -> None:
    install(staged, "--confirm")

    binding = active_binding(paper_runtime.root)
    assert binding.strategy_version == "ALPHATRADER_COMPOUNDER_MONTHLY_V2"
    assert (
        binding.strategy_authorization_fingerprint
        == read_strategy_authorization(staged).fingerprint()
    )
    assert binding.risk_policy_fingerprint == paper_risk_policy_v2().fingerprint()


def test_the_installed_runtime_is_accepted_by_composition(paper_runtime: Any, staged: Path) -> None:
    install(staged, "--confirm")

    report = readiness(paper_runtime)
    assert report["ready"] is True, report["detail"]
    assert report["binding_version"] == RUNTIME_BINDING_V4_VERSION
    assert report["operator_inputs"]["complete"] is True


def test_the_post_install_report_is_the_verify_scripts(paper_runtime: Any, staged: Path) -> None:
    run = install(staged, "--confirm")
    spec = importlib.util.spec_from_file_location(
        "verify_operator_runtime", REPO_ROOT / "scripts" / "verify_operator_runtime.py"
    )
    assert spec is not None and spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)

    expected = script.render(script.survey(Path(".operations"))).splitlines()

    assert expected
    for line in expected:
        assert line in run.output.splitlines(), line


# --------------------------------------------------------------------------- #
# AC3 — refused before any write
# --------------------------------------------------------------------------- #


def test_a_tampered_staged_file_is_refused_before_any_write(
    paper_runtime: Any, staged: Path
) -> None:
    universe = staged / "runtime" / "deployment_universe.json"
    body = json.loads(universe.read_text(encoding="utf-8"))
    body["members"] = body["members"][:1]  # one reviewed member quietly dropped
    universe.write_text(json.dumps(body), encoding="utf-8")
    before = tree_digest(paper_runtime.root)

    run = install(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_STAGED_ARTEFACT_MISMATCH" in run.output
    assert "does not match the SHA-256 the manifest records" in run.output
    assert tree_digest(paper_runtime.root) == before


def test_a_manifest_for_another_binding_is_refused_before_any_write(
    paper_runtime: Any, staged: Path
) -> None:
    body = manifest(staged)
    body["target_binding"]["fingerprint"] = "9" * 64
    (staged / "MANIFEST.json").write_text(json.dumps(body), encoding="utf-8")
    before = tree_digest(paper_runtime.root)

    run = install(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_TARGET_MISMATCH" in run.output
    assert tree_digest(paper_runtime.root) == before


def test_a_capability_for_another_universe_is_refused_before_any_write(
    paper_runtime: Any, staged: Path
) -> None:
    other = mapping_from_evidence(
        identities=COMPANIES,
        provider_assets={row["symbol"]: row for row in ASSETS},
        universe=SOURCE_UNIVERSE,
        universe_as_of=AS_OF,
        evidence_at="2026-12-01T09:00:00+00:00",
        provider_evidence_fingerprint="d" * 64,
    )
    crossed = deployment_capability(other, fractionable_universe(other))
    write_deployment_capability(staged, crossed)
    restamp(staged, "DEPLOYMENT_CAPABILITY", crossed.fingerprint())
    before = tree_digest(paper_runtime.root)

    run = install(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_STAGED_ARTEFACT_MISMATCH" in run.output
    assert "capability was proven for a different mapping or universe" in run.output
    assert tree_digest(paper_runtime.root) == before


def test_a_staging_read_from_another_account_is_refused_before_any_write(
    paper_runtime: Any, tmp_path: Path, cli: None
) -> None:
    disarm(paper_runtime)
    out = stage(paper_runtime, tmp_path / "staging", evidence=venue(account_id=OTHER_ACCOUNT_ID))
    issue_grant(out)
    before = tree_digest(paper_runtime.root)

    run = install(out, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_STAGED_ARTEFACT_MISMATCH" in run.output
    assert "cannot be tied to the account these books belong to" in run.output
    assert tree_digest(paper_runtime.root) == before


def test_a_grant_that_does_not_cover_the_staged_universe_is_refused_before_any_write(
    paper_runtime: Any, tmp_path: Path, cli: None
) -> None:
    disarm(paper_runtime)
    out = stage(paper_runtime, tmp_path / "staging")  # still the reviewed grant
    before = tree_digest(paper_runtime.root)

    run = install(out, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_GRANT_DOES_NOT_COVER_UNIVERSE" in run.output
    assert tree_digest(paper_runtime.root) == before


def test_a_staged_risk_policy_that_is_not_the_approved_one_is_refused(
    paper_runtime: Any, staged: Path
) -> None:
    path = staged / "runtime" / "risk_policy.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["max_position_weight"] = 0.5
    path.write_text(json.dumps(body), encoding="utf-8")
    restamp(staged, "RISK_POLICY")
    before = tree_digest(paper_runtime.root)

    run = install(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_STAGED_ARTEFACT_MISMATCH" in run.output
    assert "not the approved policy in this build" in run.output
    assert tree_digest(paper_runtime.root) == before


# --------------------------------------------------------------------------- #
# AC4 — a runtime that is not safe to change
# --------------------------------------------------------------------------- #


def test_an_armed_runtime_is_refused(paper_runtime: Any, tmp_path: Path, cli: None) -> None:
    out = stage(paper_runtime, tmp_path / "staging")
    issue_grant(out)
    before = tree_digest(paper_runtime.root)

    run = install(out, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_RUNTIME_NOT_QUIESCENT: the runtime is armed" in run.output
    assert tree_digest(paper_runtime.root) == before


def test_a_run_in_progress_is_refused(paper_runtime: Any, staged: Path) -> None:
    RunLeaseStore(paper_runtime.root).acquire(
        run_id="ops-run-1",
        account_binding_fingerprint=paper_runtime.account,
        clock=paper_runtime.clock,
    )
    before = tree_digest(paper_runtime.root)

    run = install(staged, "--confirm")

    assert run.exit_code == 1
    assert (
        "STOPPED: DEPLOYMENT_RUNTIME_NOT_QUIESCENT: run ops-run-1 holds the run lease" in run.output
    )
    assert tree_digest(paper_runtime.root) == before


def test_an_unresolved_submission_is_refused(paper_runtime: Any, staged: Path) -> None:
    from decimal import Decimal

    from stock_screener.execution import OrderSide
    from stock_screener.execution.external import (
        SubmissionIntent,
        SubmissionIntentLog,
        client_order_id_for,
    )

    SubmissionIntentLog(paper_runtime.root / "submissions").record_intent(
        SubmissionIntent(
            order_id="ORD-1",
            client_order_id=client_order_id_for("ORD-1"),
            execution_plan_id="PLAN-1",
            binding_fingerprint=paper_runtime.account,
            symbol="AAA",
            side=OrderSide.BUY,
            quantity=Decimal(10),
            recorded_at="2026-11-02T14:35:00+00:00",
        )
    )
    before = tree_digest(paper_runtime.root)

    run = install(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_RUNTIME_NOT_QUIESCENT: submissions" in run.output
    assert "were never resolved" in run.output
    assert tree_digest(paper_runtime.root) == before


def test_a_decision_awaiting_execution_is_refused(paper_runtime: Any, staged: Path) -> None:
    from stock_screener.paper_runtime import (
        DecisionStatus,
        PersistedStrategyDecision,
        StrategyDecisionStore,
    )
    from stock_screener.portfolio_risk import SecurityIdentity
    from stock_screener.strategies import (
        CompounderMonthlyStrategy,
        StrategyInputBundle,
        StrategyInputRecord,
    )

    session = "2026-10-30"
    bundle = StrategyInputBundle(
        as_of=session,
        score_version="COMPOUNDER_V1_2",
        universe_fingerprint="u" * 64,
        records=tuple(
            StrategyInputRecord(
                identity=SecurityIdentity(kind="COMPANY", identity_id=index),
                final_score=90.0 - index,
                scoring_status="SCORED",
                freshness="CURRENT",
                score_date=session,
                score_version="COMPOUNDER_V1_2",
                calculated_at="2026-10-30T07:40:00+00:00",
                source_fingerprint=f"fp-{index}",
            )
            for index in range(1, 22)
        ),
    )
    StrategyDecisionStore(paper_runtime.root).record(
        PersistedStrategyDecision(
            decision=CompounderMonthlyStrategy().decide(
                bundle, session=session, calendar=paper_runtime.calendar
            ),
            status=DecisionStatus.PENDING_EXECUTION,
            runtime_id=paper_runtime.binding.runtime_id,
            strategy_authorization_fingerprint=paper_runtime.binding.strategy_authorization_fingerprint,
            recorded_at="2026-10-30T20:00:30+00:00",
        )
    )
    before = tree_digest(paper_runtime.root)

    run = install(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_RUNTIME_NOT_QUIESCENT: decision 2026-10-30" in run.output
    assert tree_digest(paper_runtime.root) == before


def test_an_unreadable_execution_journal_is_refused_not_read_as_empty(
    paper_runtime: Any, staged: Path
) -> None:
    journal = paper_runtime.root / "runtime" / "execution" / "journal"
    journal.mkdir(parents=True, exist_ok=True)
    (journal / "000000000001.json").write_text("{ not json", encoding="utf-8")
    before = tree_digest(paper_runtime.root)

    run = install(staged, "--confirm")

    assert run.exit_code == 1
    assert (
        "STOPPED: DEPLOYMENT_RUNTIME_NOT_QUIESCENT: the execution journal cannot be read"
        in run.output
    )
    assert tree_digest(paper_runtime.root) == before


# --------------------------------------------------------------------------- #
# AC5 — idempotent
# --------------------------------------------------------------------------- #


def test_a_second_install_after_success_is_a_no_op_that_says_so(
    paper_runtime: Any, staged: Path
) -> None:
    install(staged, "--confirm")
    before = tree_digest(paper_runtime.root)

    run = install(staged, "--confirm")

    assert run.exit_code == 0, run.output
    assert "ALREADY INSTALLED" in run.output
    assert tree_digest(paper_runtime.root) == before
    assert len(RuntimeBindingHistory(paper_runtime.root).records()) == 1


# --------------------------------------------------------------------------- #
# AC6 — a failure after each step leaves a runtime composition refuses
# --------------------------------------------------------------------------- #


def _fail(message: str) -> Any:
    def failing(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError(message)

    return failing


def test_before_the_install_the_v1_runtime_is_refused_by_composition(
    paper_runtime: Any, staged: Path
) -> None:
    report = readiness(paper_runtime)

    assert report["ready"] is False
    assert "RUNTIME_SYMBOL_MAPPING_NOT_AUTHORED" in report["detail"]


def test_a_failure_part_way_through_step_one_leaves_a_runtime_composition_refuses(
    paper_runtime: Any, staged: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from stock_screener.paper_runtime import operator_inputs

    monkeypatch.setattr(operator_inputs, "write_deployment_capability", _fail("disk full"))

    run = install(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_INSTALL_INTERRUPTED" in run.output
    assert "RUNTIME_RISK_POLICY_NOT_AUTHORED" in run.output
    assert active_binding(paper_runtime.root).fingerprint() == paper_runtime.binding.fingerprint()
    report = readiness(paper_runtime)
    assert report["ready"] is False
    assert "RUNTIME_RISK_POLICY_NOT_AUTHORED" in report["detail"]


def test_a_failure_after_step_one_leaves_v1_and_a_runtime_composition_refuses(
    paper_runtime: Any, staged: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from stock_screener.paper_runtime import rebind

    monkeypatch.setattr(rebind, "revise_deployment", _fail("injected after step 1"))

    run = install(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_INSTALL_INTERRUPTED" in run.output
    assert "the install stopped at step 2" in run.output
    assert "(unchanged)" in run.output
    assert active_binding(paper_runtime.root).version == "PAPER_OPERATIONS_RUNTIME_BINDING_V1"
    report = readiness(paper_runtime)
    assert report["ready"] is False
    assert "RUNTIME_RISK_POLICY_NOT_AUTHORED" in report["detail"]


def test_a_failure_after_step_two_leaves_v4_and_a_runtime_composition_refuses(
    paper_runtime: Any, staged: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from stock_screener.paper_runtime import operator_inputs

    monkeypatch.setattr(operator_inputs, "write_risk_policy", _fail("injected after step 2"))

    run = install(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_INSTALL_INTERRUPTED" in run.output
    assert "the install stopped at step 3" in run.output
    assert "(this staging's binding)" in run.output
    assert active_binding(paper_runtime.root).version == RUNTIME_BINDING_V4_VERSION
    report = readiness(paper_runtime)
    assert report["ready"] is False
    assert "RUNTIME_RISK_POLICY_NOT_AUTHORED" in report["detail"]


@pytest.mark.parametrize(
    ("module", "name"),
    [
        ("operator_inputs", "write_deployment_capability"),
        ("rebind", "revise_deployment"),
        ("operator_inputs", "write_risk_policy"),
    ],
)
def test_the_same_install_run_again_finishes_from_where_it_stopped(
    paper_runtime: Any, staged: Path, monkeypatch: pytest.MonkeyPatch, module: str, name: str
) -> None:
    import stock_screener.paper_runtime as package

    with monkeypatch.context() as patch:
        patch.setattr(getattr(package, module), name, _fail("interrupted"))
        assert install(staged, "--confirm").exit_code == 1

    run = install(staged, "--confirm")

    assert run.exit_code == 0, run.output
    assert readiness(paper_runtime)["ready"] is True
    assert [row.binding.version for row in RuntimeBindingHistory(paper_runtime.root).records()] == [
        RUNTIME_BINDING_V4_VERSION
    ]


@pytest.mark.parametrize("policy", ["another", "the staged one"])
def test_a_v1_root_already_holding_a_risk_policy_is_refused_and_left_untouched(
    paper_runtime: Any, staged: Path, policy: str
) -> None:
    path = paper_runtime.root / "runtime" / "risk_policy.json"
    if policy == "another":
        write_risk_policy(
            paper_runtime.root, {"policy_id": "OPERATOR_DRAFT", "policy_version": "V0"}
        )
    else:
        shutil.copyfile(staged / "runtime" / "risk_policy.json", path)
    held = path.read_bytes()
    before = tree_digest(paper_runtime.root)

    run = install(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_RISK_POLICY_ALREADY_PRESENT" in run.output
    assert "the owner decides what to do with it" in run.output
    assert path.read_bytes() == held
    assert tree_digest(paper_runtime.root) == before


# --------------------------------------------------------------------------- #
# a V4 predecessor, and predecessors the install does not take
# --------------------------------------------------------------------------- #


def test_a_v4_runtime_takes_a_later_staging_directly(
    paper_runtime: Any, staged: Path, tmp_path: Path
) -> None:
    install(staged, "--confirm")
    first = active_binding(paper_runtime.root)
    later = stage(paper_runtime, tmp_path / "staging-later", read_at=RESTAGED_AT)
    issue_grant(later)

    run = install(later, "--confirm")

    assert run.exit_code == 0, run.output
    binding = active_binding(paper_runtime.root)
    assert binding.predecessor_fingerprint == first.fingerprint()
    assert binding.deployment_universe_fingerprint != first.deployment_universe_fingerprint
    assert binding.account_binding_fingerprint == paper_runtime.binding.account_binding_fingerprint
    assert readiness(paper_runtime)["ready"] is True


def test_a_v4_runtime_holding_another_risk_policy_is_refused(
    paper_runtime: Any, staged: Path, tmp_path: Path
) -> None:
    install(staged, "--confirm")
    path = paper_runtime.root / "runtime" / "risk_policy.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["max_position_weight"] = 0.5
    path.write_text(json.dumps(body), encoding="utf-8")
    later = stage(paper_runtime, tmp_path / "staging-later", read_at=RESTAGED_AT)
    issue_grant(later)
    before = tree_digest(paper_runtime.root)

    run = install(later, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_RISK_POLICY_ALREADY_PRESENT" in run.output
    assert tree_digest(paper_runtime.root) == before


def test_a_v4_runtime_refuses_an_identity_for_another_account(
    paper_runtime: Any, staged: Path, tmp_path: Path
) -> None:
    install(staged, "--confirm")
    later = stage(
        paper_runtime,
        tmp_path / "staging-later",
        evidence=venue(read_at=RESTAGED_AT, account_id=OTHER_ACCOUNT_ID),
    )
    issue_grant(later)
    before = tree_digest(paper_runtime.root)

    run = install(later, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_STAGED_ARTEFACT_MISMATCH" in run.output
    assert "never changes the account" in run.output
    assert tree_digest(paper_runtime.root) == before


def test_a_v3_predecessor_is_refused(paper_runtime: Any, tmp_path: Path, cli: None) -> None:
    from stock_screener.strategies import CompounderMonthlyFractionableStrategy

    disarm(paper_runtime)
    mapping = mapping_from_evidence(
        identities=COMPANIES,
        provider_assets={row["symbol"]: row for row in ASSETS},
        universe=SOURCE_UNIVERSE,
        universe_as_of=AS_OF,
        evidence_at="2026-11-20T09:00:00+00:00",
        provider_evidence_fingerprint="e" * 64,
    )
    universe = fractionable_universe(mapping)
    strategy = CompounderMonthlyFractionableStrategy(universe)
    revise_deployment(
        root=paper_runtime.root,
        strategy=strategy,
        authorization=StrategyDeploymentAuthorizationV2(
            authorization_id="V3_GRANT",
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.strategy_version,
            strategy_fingerprint=strategy.fingerprint(),
            deployment_universe_version=DEPLOYMENT_UNIVERSE_VERSION,
            deployment_universe_fingerprint=universe.fingerprint(),
            code_commit="3e254a2",
            created_at=STAGED_AT,
        ),
        risk_policy=paper_risk_policy_v2(),
        mapping=mapping,
        universe=universe,
        capability=deployment_capability(mapping, universe),
        account_binding_fingerprint=paper_runtime.account,
        reason="a V3 runtime",
        now=STAGED_AT,
        confirmed=True,
    )
    out = stage(paper_runtime, tmp_path / "staging")
    issue_grant(out)
    before = tree_digest(paper_runtime.root)

    run = install(out, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_INSTALL_REFUSED" in run.output
    assert "PAPER_OPERATIONS_RUNTIME_BINDING_V3" in run.output
    assert tree_digest(paper_runtime.root) == before


# --------------------------------------------------------------------------- #
# AC7 — never arms, and constructs no host
# --------------------------------------------------------------------------- #


def test_the_install_leaves_the_runtime_disarmed(paper_runtime: Any, staged: Path) -> None:
    arming = paper_runtime.root / "arming.json"
    held = arming.read_bytes()

    run = install(staged, "--confirm")

    assert "NOT ARMED" in run.output
    assert arming.read_bytes() == held
    assert ArmingStore(paper_runtime.root).current() is None


def test_nothing_in_the_install_can_arm_or_reach_a_host() -> None:
    import stock_screener.cli as cli
    from stock_screener.paper_runtime import deployment_install

    sources = {
        "module": inspect.getsource(deployment_install),
        "command": inspect.getsource(cli.paper_ops_deployment_install_command),
    }
    forbidden = {
        "arm",
        "PaperOperationsAuthorization",
        "AlpacaPaperPreflightRun",
        "AlpacaPaperHttpTransport",
        "AlpacaPaperAdapter",
        "from_settings",
        "httpx",
        "compose_operations",
    }

    for label, source in sources.items():
        names = {
            node.attr if isinstance(node, ast.Attribute) else node.id
            for node in ast.walk(ast.parse(source.lstrip() if label == "command" else source))
            if isinstance(node, ast.Attribute | ast.Name)
        }
        imported = {
            alias.name
            for node in ast.walk(ast.parse(source.lstrip() if label == "command" else source))
            if isinstance(node, ast.Import | ast.ImportFrom)
            for alias in node.names
        }
        assert not (names | imported) & forbidden, (label, (names | imported) & forbidden)


def test_no_run_path_module_imports_the_install_command() -> None:
    # The install writes the runtime root and moves its binding. A scheduled
    # run must never be able to reach it; only the owner's command does.
    runtime = REPO_ROOT / "src" / "stock_screener" / "paper_runtime"
    importers = []
    for path in sorted(runtime.glob("*.py")):
        if path.name in {"deployment_install.py", "__init__.py"}:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and (
                (node.module or "").endswith("deployment_install")
                or any(alias.name == "deployment_install" for alias in node.names)
            ):
                importers.append(path.name)

    assert importers == []
