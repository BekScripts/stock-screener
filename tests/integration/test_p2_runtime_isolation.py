"""A deployment phase never reaches a runtime root it was not given.

Six tests across three phase suites used to assert this by inspecting the
repository's own `.operations` directory: the real runtime stayed bound to V1, no
soak appeared, nothing was written. Those assertions were true and worth making,
and they were also unportable — a clean checkout has no operator runtime, so in
CI they failed for the one reason that proves nothing.

The two concerns were tangled. "Did *that* run touch *my* machine" is evidence
about one execution on one developer's disk. "Can this code touch a runtime root
it was not handed" is a property of the software, and it is the property that
makes the first statement true as a consequence rather than as a coincidence.

So this module proves the software property, portably: a bystander runtime is
bootstrapped, the full phase sequence runs against a *different* root, and the
bystander is compared byte for byte afterwards. The operator-machine inspection
moved to `scripts/verify_operator_runtime.py`, which reports on a real root when
one exists and is not part of the CI gate.
"""

from __future__ import annotations

import ast
import hashlib
from pathlib import Path
from typing import Any

import pytest

from stock_screener.paper_runtime import (
    DEPLOYMENT_UNIVERSE_VERSION,
    deployment_capability,
    fractionable_universe,
    mapping_from_evidence,
    paper_risk_policy_v2,
    revise_deployment,
    write_account_identity,
    write_deployment_capability,
    write_deployment_universe,
    write_risk_policy,
    write_strategy_authorization,
    write_symbol_mapping,
)
from stock_screener.strategies import (
    CompounderMonthlyFractionableStrategy,
    StrategyDeploymentAuthorizationV2,
)

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
NOW = "2026-11-02T14:35:00+00:00"

FRACTIONABLE: dict[int, str] = {1: "AAA", 2: "BBB"}
WHOLE_SHARE: dict[int, str] = {3: "CCC"}
ALL_SYMBOLS: dict[int, str] = {**FRACTIONABLE, **WHOLE_SHARE}


def digest_tree(root: Path) -> dict[str, str]:
    """Every file under a root, by relative path and content digest.

    Compared as a mapping rather than a count so a replaced file is as visible
    as an added one.

    Args:
        root: The directory to digest.

    Returns:
        Relative path to sha256. Empty for a root that does not exist.
    """
    if not root.exists():
        return {}
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def account_identity() -> Any:
    """The account identity for the test paper account."""
    from stock_screener.execution.external import (
        BrokerEnvironment,
        ExternalBrokerAccountIdentity,
        account_fingerprint,
    )

    return ExternalBrokerAccountIdentity(
        provider="ALPACA",
        environment=BrokerEnvironment.PAPER,
        account_fingerprint_hex=account_fingerprint(ACCOUNT_ID),
    )


def full_mapping() -> Any:
    """The full mapping: fractionable names and one whole-share-only name."""
    return mapping_from_evidence(
        identities=dict(ALL_SYMBOLS),
        provider_assets={
            value: {
                "id": f"asset-{value.lower()}",
                "symbol": value,
                "class": "us_equity",
                "exchange": "NASDAQ",
                "status": "active",
                "tradable": True,
                "fractionable": value not in set(WHOLE_SHARE.values()),
            }
            for value in ALL_SYMBOLS.values()
        },
        universe="TEST",
        universe_as_of="2026-08-26",
        evidence_at=NOW,
        provider_evidence_fingerprint="e" * 64,
    )


def run_the_deployment_phase(root: Path, account: str) -> Any:
    """Author every operator artefact and revise the binding, in one root.

    The whole sequence the phases perform, so the bystander comparison is
    against real work rather than a token write.

    Args:
        root: The operations root to work in.
        account: The account binding fingerprint that root was bootstrapped on.

    Returns:
        The resulting V4 binding.
    """
    mapping = full_mapping()
    universe = fractionable_universe(mapping)
    capability = deployment_capability(mapping, universe)
    strategy = CompounderMonthlyFractionableStrategy(universe)
    grant = StrategyDeploymentAuthorizationV2(
        authorization_id="ISOLATION_GRANT",
        strategy_id=strategy.strategy_id,
        strategy_version=strategy.strategy_version,
        strategy_fingerprint=strategy.fingerprint(),
        deployment_universe_version=DEPLOYMENT_UNIVERSE_VERSION,
        deployment_universe_fingerprint=universe.fingerprint(),
        code_commit="12ec8e9",
        created_at=NOW,
    )

    write_risk_policy(
        root,
        {
            "policy_id": "ALPHATRADER_PAPER",
            "policy_version": "V2",
            "construction_mode": "PRESERVE_ABSOLUTE_WEIGHTS",
            "max_gross_exposure": 1.0,
            "max_net_exposure": 1.0,
            "max_position_weight": 1.0,
            "max_positions": None,
            "min_cash_weight": 0.0,
            "max_trade_notional_weight": None,
            "min_position_weight": None,
            "max_portfolio_volatility": None,
            "max_position_adv_fraction": None,
            "max_trade_adv_fraction": None,
            "drawdown_bands": [[-0.20, 0.0, "drawdown>=20%"]],
            "max_risk_metric_age_seconds": 345600.0,
            "correlation_threshold": None,
            "max_correlated_pair_exposure": None,
            "production_authorized": False,
        },
    )
    write_symbol_mapping(
        root,
        [
            {
                "kind": "COMPANY",
                "identity_id": key,
                "symbol": value,
                "fractionable": value not in set(WHOLE_SHARE.values()),
            }
            for key, value in ALL_SYMBOLS.items()
        ],
    )
    write_deployment_universe(root, universe)
    write_deployment_capability(root, capability)
    write_strategy_authorization(root, grant)
    write_account_identity(root, account_identity())

    return revise_deployment(
        root=root,
        strategy=strategy,
        authorization=grant,
        risk_policy=paper_risk_policy_v2(),
        mapping=mapping,
        universe=universe,
        capability=capability,
        account_binding_fingerprint=account,
        account_identity=account_identity(),
        reason="runtime isolation regression",
        now=NOW,
        code_commit="12ec8e9",
        confirmed=True,
    )


def bootstrap_bystander(root: Path) -> str:
    """Bootstrap a second, independent V1 runtime that nothing should touch.

    Built through the production bootstrap, so it is a real runtime rather than
    a directory of plausible files — a comparison against a fake would not show
    that the code leaves a *runtime* alone.

    Args:
        root: Where to open it.

    Returns:
        Its account binding fingerprint.
    """
    from dataclasses import dataclass, field
    from decimal import Decimal

    from stock_screener.execution import ExecutionCalendar
    from stock_screener.execution.external import (
        BrokerCapabilities,
        BrokerEnvironment,
        ExternalBrokerAccountBinding,
        prove_paper_environment,
    )
    from stock_screener.paper_operations.strategy_schedule import StrategyOperationsSchedule
    from stock_screener.paper_runtime import bootstrap_paper_book
    from stock_screener.strategies import CompounderMonthlyStrategy

    @dataclass
    class _Snapshot:
        """The venue's view of a clean account at bootstrap."""

        account_binding_fingerprint: str
        cash: Any = Decimal("100000.00")
        positions: tuple[Any, ...] = field(default_factory=tuple)

    calendar = ExecutionCalendar(
        sessions=("2026-10-28", "2026-10-29", "2026-10-30", "2026-11-02"), name="BYSTANDER"
    )
    schedule = StrategyOperationsSchedule(
        schedule_id="ALPHATRADER_PAPER_V1_1", timezone="America/New_York", calendar=calendar
    )
    external = ExternalBrokerAccountBinding.paper(
        provider="ALPACA",
        account_id="paper-account-bystander",
        proof=prove_paper_environment(
            environment=BrokerEnvironment.PAPER, base_url=PAPER, key_id="PKTESTKEY01"
        ),
        capabilities=BrokerCapabilities(fractional_quantities=True),
    )
    account = external.binding_fingerprint()
    strategy = CompounderMonthlyStrategy()
    bootstrap_paper_book(
        root=root,
        runtime_id="bystander1",
        account=_Snapshot(account_binding_fingerprint=account),
        account_evidence_fingerprint="ev-" + "a" * 61,
        open_orders=0,
        strategy_id=strategy.strategy_id,
        strategy_version=strategy.strategy_version,
        strategy_fingerprint=strategy.fingerprint(),
        strategy_authorization_fingerprint="c" * 64,
        operations_policy_fingerprint="pol",
        calendar_fingerprint=calendar.fingerprint(),
        schedule_fingerprint=schedule.fingerprint(),
        code_commit="12ec8e9",
        now="2026-10-28T12:00:00+00:00",
        confirmed=True,
    )
    return account


# --------------------------------------------------------------------------- #
# the property that makes the operator-machine claim a consequence
# --------------------------------------------------------------------------- #


@pytest.mark.integration
def test_a_deployment_phase_leaves_another_runtime_byte_identical(
    paper_runtime: Any, tmp_path: Path
) -> None:
    """The portable form of "it did not touch the real root".

    Two real runtimes. The whole phase sequence — six operator artefacts and a
    lineage-preserving revision — runs in one, and the other is compared file
    by file afterwards.
    """
    bystander = tmp_path / "bystander" / ".operations"
    bootstrap_bystander(bystander)
    before = digest_tree(bystander)

    binding = run_the_deployment_phase(paper_runtime.root, paper_runtime.account)

    assert before
    assert digest_tree(bystander) == before
    assert binding.version == "PAPER_OPERATIONS_RUNTIME_BINDING_V4"


@pytest.mark.integration
def test_a_deployment_phase_leaves_another_runtime_bound_to_v1(
    paper_runtime: Any, tmp_path: Path
) -> None:
    """And the bystander's binding is still the one it was opened at.

    Byte equality already implies this; asserted separately because "still
    bound to V1" is the claim the phase reports, and reading it through the
    production resolver is what proves the resolver agrees.
    """
    from stock_screener.paper_runtime import active_binding

    bystander = tmp_path / "bystander" / ".operations"
    bootstrap_bystander(bystander)

    run_the_deployment_phase(paper_runtime.root, paper_runtime.account)
    resolved = active_binding(bystander)

    assert resolved.version == "PAPER_OPERATIONS_RUNTIME_BINDING_V1"
    assert resolved.strategy_version == "ALPHATRADER_COMPOUNDER_MONTHLY_V1"
    assert not (bystander / "runtime" / "bindings").exists()


@pytest.mark.integration
def test_a_deployment_phase_writes_no_operator_artefact_elsewhere(
    paper_runtime: Any, tmp_path: Path
) -> None:
    """None of the six artefacts appears in a root that was not given."""
    bystander = tmp_path / "bystander" / ".operations"
    bootstrap_bystander(bystander)

    run_the_deployment_phase(paper_runtime.root, paper_runtime.account)

    for name in (
        "risk_policy.json",
        "symbol_mapping.json",
        "deployment_universe.json",
        "deployment_capability.json",
        "strategy_authorization.json",
        "account_identity.json",
    ):
        assert not (bystander / "runtime" / name).exists(), name
        assert (paper_runtime.root / "runtime" / name).exists(), name


@pytest.mark.integration
def test_a_deployment_phase_creates_no_soak_anywhere(paper_runtime: Any, tmp_path: Path) -> None:
    """The portable form of "no V3 soak was created".

    A deployment revision is not a soak activation, and neither root gains one.
    """
    bystander = tmp_path / "bystander" / ".operations"
    bootstrap_bystander(bystander)

    run_the_deployment_phase(paper_runtime.root, paper_runtime.account)

    assert not (bystander / "soak").exists()
    assert not (paper_runtime.root / "soak").exists()


@pytest.mark.integration
def test_no_soak_protocol_beyond_v2_exists_in_production() -> None:
    """The other half of "no V3 soak": the version cannot be named.

    A protocol this build cannot name is a protocol it cannot arm, which is a
    stronger statement than any one directory being empty.
    """
    offenders: list[str] = []
    for path in sorted((REPO_ROOT / "src").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for marker in ("PAPER_SHADOW_SOAK_PROTOCOL_V3", "SOAK_PROTOCOL_V3"):
            if marker in text:
                offenders.append(f"{path.name}: {marker}")

    assert offenders == []


@pytest.mark.integration
def test_no_runtime_library_module_resolves_the_operations_root_itself() -> None:
    """Every writer takes its root as an argument.

    This is what makes the isolation above structural rather than incidental. A
    module that built `Path(".operations")` would resolve against the *current
    working directory* and so could write outside the root it was handed — and
    no bystander comparison would catch it on the one machine where the cwd
    happened to be the repository.

    Narrowed to that construction on purpose. `.operations` also appears as a
    path *segment* joined under a caller's root — `OPERATIONS_DIRECTORY`, and
    the drill harness's per-drill subdirectory — and those are relative by
    construction, so flagging every occurrence of the string would be a guard
    that fails on correct code and gets deleted.

    The CLI is the one legitimate place to choose the default, which is what a
    composition root is for.
    """
    offenders: list[str] = []
    for directory in ("paper_runtime", "paper_operations", "execution", "portfolio_accounting"):
        for path in sorted((REPO_ROOT / "src" / "stock_screener" / directory).rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and getattr(node.func, "id", "") == "Path"
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and str(node.args[0].value).startswith(".operations")
                ):
                    offenders.append(f"{path.relative_to(REPO_ROOT)}:{node.lineno}")

    assert offenders == []


@pytest.mark.integration
def test_the_cli_is_the_only_place_that_chooses_the_default_root() -> None:
    """And it chooses it once, in one named function."""
    tree = ast.parse((REPO_ROOT / "src" / "stock_screener" / "cli.py").read_text(encoding="utf-8"))
    choosers = [
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef)
        and any(
            isinstance(inner, ast.Constant) and str(inner.value).startswith(".operations")
            for inner in ast.walk(node)
        )
    ]

    assert choosers == ["_operations_root"]
