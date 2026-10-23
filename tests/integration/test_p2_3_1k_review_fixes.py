"""P2.3.1K — the nine review findings, and the guards that were missing.

An independent review of the deployment work found nine defects, all of which
verified. Three of them contradicted rules this repository had already written
down, and one — the runtime binding the CLI actually loads — meant the whole
supersession chain was inert in production while the test suite stayed green.

That last one is the reason this module leads with a CLI test. The suite passed
with the defect present because every harness called `active_binding(root)`
explicitly, which is what production *should* have done: the tests were more
correct than the code under test, so they could not see it. A guard that drives
the real command is the only kind that could.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest

from stock_screener.paper_runtime import (
    DEPLOYMENT_UNIVERSE_VERSION,
    RUNTIME_BINDING_V4_VERSION,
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
    STRATEGY_VERSION,
    STRATEGY_VERSION_V2,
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


# --------------------------------------------------------------------------- #
# harness
# --------------------------------------------------------------------------- #


def provider_asset(symbol: str, **overrides: Any) -> dict[str, Any]:
    """One provider asset payload."""
    asset: dict[str, Any] = {
        "id": f"asset-{symbol.lower()}",
        "symbol": symbol,
        "class": "us_equity",
        "exchange": "NASDAQ",
        "status": "active",
        "tradable": True,
        "fractionable": symbol not in set(WHOLE_SHARE.values()),
    }
    asset.update(overrides)
    return asset


def full_mapping() -> Any:
    """The full mapping: fractionable names and one whole-share-only name."""
    return mapping_from_evidence(
        identities=dict(ALL_SYMBOLS),
        provider_assets={value: provider_asset(value) for value in ALL_SYMBOLS.values()},
        universe="TEST",
        universe_as_of="2026-08-26",
        evidence_at=NOW,
        provider_evidence_fingerprint="e" * 64,
    )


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


def author_v4(paper_runtime: Any) -> Any:
    """Revise a temporary runtime to a V4 deployment, writing every artefact."""
    root = paper_runtime.root
    mapping = full_mapping()
    universe = fractionable_universe(mapping)
    capability = deployment_capability(mapping, universe)
    strategy = CompounderMonthlyFractionableStrategy(universe)
    grant = StrategyDeploymentAuthorizationV2(
        authorization_id="TEST_GRANT_V2",
        strategy_id=strategy.strategy_id,
        strategy_version=strategy.strategy_version,
        strategy_fingerprint=strategy.fingerprint(),
        deployment_universe_version=DEPLOYMENT_UNIVERSE_VERSION,
        deployment_universe_fingerprint=universe.fingerprint(),
        code_commit="9ef7151",
        created_at=NOW,
    )

    write_risk_policy(
        root,
        {
            "policy_id": "ALPHATRADER_PAPER",
            "policy_version": "V2",
            "max_gross_exposure": 1.0,
            "max_net_exposure": 1.0,
            "max_position_weight": 1.0,
            "max_positions": None,
            "min_cash_weight": 0.0,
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
        account_binding_fingerprint=paper_runtime.account,
        account_identity=account_identity(),
        reason="P2.3.1K review fixes",
        now=NOW,
        code_commit="9ef7151",
        confirmed=True,
    )


def execution_slot(paper_runtime: Any) -> Any:
    """The schedule's first execution-purpose slot."""
    for session in paper_runtime.calendar.sessions:
        for slot in paper_runtime.schedule.slots_for_session(session):
            if slot.purpose.may_mutate:
                return slot
    raise AssertionError("the schedule declares no execution slot")


def bound_strategy(binding: Any) -> Any:
    """The strategy production's resolver builds for this binding."""
    from stock_screener.paper_runtime.resolver import resolve_strategy

    return resolve_strategy(
        strategy_id=binding.strategy_id,
        strategy_version=binding.strategy_version,
        strategy_fingerprint=binding.strategy_fingerprint,
    )


def drive_runtime_status(
    paper_runtime: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Any:
    """Invoke the real `paper-ops runtime-status` against a temporary root.

    The market calendar is stubbed to the fixture's. It comes from stored
    benchmark prices, which a temp database has none of — and it is not what
    these tests are about. Nothing else is substituted: the command resolves
    the binding, the strategy and the artefacts itself.
    """
    from typer.testing import CliRunner

    import stock_screener.cli as module
    from stock_screener.cli import app

    monkeypatch.setattr(module, "_runtime_calendar", lambda *_a, **_k: paper_runtime.calendar)
    monkeypatch.chdir(tmp_path)
    return CliRunner().invoke(app, ["paper-ops", "runtime-status"])


# --------------------------------------------------------------------------- #
# §8 the CLI reads the binding in force
# --------------------------------------------------------------------------- #


@pytest.mark.integration
def test_no_operational_cli_command_reads_the_origin_binding() -> None:
    """The origin binding is bootstrap evidence, not the binding in force.

    `RuntimeBindingStore.require()` returns `runtime/binding.json` — the
    binding a runtime was opened at. Every operational command must instead
    resolve the supersession chain, or a revised deployment runs as the V1 it
    was bootstrapped at, whatever its chain says.
    """
    source = (REPO_ROOT / "src" / "stock_screener" / "cli.py").read_text(encoding="utf-8")

    assert "RuntimeBindingStore(root).require()" not in source
    assert source.count("binding = active_binding(root)") == 4


@pytest.mark.integration
def test_runtime_status_reports_the_superseding_binding(
    paper_runtime: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The guard that was missing, driven through the real command.

    Every earlier harness passed `active_binding(root)` into
    `compose_operations` itself, so none of them could notice that the CLI
    loaded the origin instead. This invokes the command.
    """
    binding = author_v4(paper_runtime)

    result = drive_runtime_status(paper_runtime, monkeypatch, tmp_path)

    reported = next(row for row in result.stdout.splitlines() if "binding fingerprint" in row)

    assert result.exit_code == 0, result.stdout
    assert binding.version == RUNTIME_BINDING_V4_VERSION
    assert STRATEGY_VERSION_V2 in result.stdout
    # The line naming the active binding carries the supersession's digest, not
    # the origin's. The origin still appears elsewhere as the predecessor, which
    # is provenance and correct — so this asserts the specific line rather than
    # a global absence.
    assert binding.fingerprint() in reported
    assert paper_runtime.binding.fingerprint() not in reported


@pytest.mark.integration
def test_runtime_status_still_reports_a_v1_only_root(
    paper_runtime: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Additive: a root with no supersession keeps reporting its origin."""
    result = drive_runtime_status(paper_runtime, monkeypatch, tmp_path)

    assert result.exit_code == 0, result.stdout
    assert paper_runtime.binding.fingerprint()[:16] in result.stdout
    assert STRATEGY_VERSION in result.stdout


@pytest.mark.integration
def test_a_broken_supersession_chain_fails_the_cli_closed(
    paper_runtime: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A chain that does not verify is never silently ignored.

    Falling back to the origin would run the strategy the operator revised
    away from, which is worse than refusing.
    """
    author_v4(paper_runtime)
    records = sorted((paper_runtime.root / "runtime" / "bindings").glob("*.json"))
    tampered = json.loads(records[0].read_text(encoding="utf-8"))
    tampered["binding"]["reason"] = "edited after the fact"
    records[0].write_text(json.dumps(tampered), encoding="utf-8")

    result = drive_runtime_status(paper_runtime, monkeypatch, tmp_path)

    assert result.exit_code == 1
    assert "RUNTIME_REBIND_HISTORY_BROKEN" in result.stdout


# --------------------------------------------------------------------------- #
# §2 the runtime reads every owner-approved limit
# --------------------------------------------------------------------------- #


@pytest.mark.integration
def test_the_runtime_reconstructs_every_owner_approved_limit(paper_runtime: Any) -> None:
    """All thirteen, not the three the engine happens to need to construct.

    The dropped ten were the loss controls: the whole drawdown ladder, the
    volatility ceiling, both ADV fractions, the per-trade cap, the correlation
    pair controls and `construction_mode`. Each would have been supplied by an
    engine default instead — and `construction_mode` defaulting to
    NORMALIZE_TO_INVESTABLE_BUDGET was measured in P2.3.1G to expand a 0.30
    request by 3.17x, which the frozen risk rule forbids outright.
    """
    from stock_screener.paper_runtime import OWNER_APPROVED_PAPER_LIMITS_V2, read_risk_policy

    write_risk_policy(
        paper_runtime.root,
        paper_risk_policy_v2().as_json()["limits"]
        | {
            "policy_id": "ALPHATRADER_PAPER",
            "policy_version": "V2",
            "max_gross_exposure": 1.0,
            "max_net_exposure": 1.0,
            "production_authorized": False,
        },
    )
    policy = read_risk_policy(paper_runtime.root)

    for name, approved in OWNER_APPROVED_PAPER_LIMITS_V2.items():
        if name in {"construction_mode", "drawdown_bands"}:
            continue
        assert getattr(policy, name) == approved, name


@pytest.mark.integration
def test_the_runtime_reconstructs_the_construction_mode(paper_runtime: Any) -> None:
    """The mode that decides whether risk may expand the strategy's request."""
    from stock_screener.paper_runtime import read_risk_policy
    from stock_screener.portfolio_risk import ConstructionMode

    write_risk_policy(
        paper_runtime.root,
        paper_risk_policy_v2().as_json()["limits"]
        | {
            "policy_id": "ALPHATRADER_PAPER",
            "policy_version": "V2",
            "max_gross_exposure": 1.0,
            "max_net_exposure": 1.0,
            "production_authorized": False,
        },
    )
    policy = read_risk_policy(paper_runtime.root)

    assert policy.construction_mode is ConstructionMode.PRESERVE_ABSOLUTE_WEIGHTS


@pytest.mark.integration
def test_the_runtime_reconstructs_the_drawdown_ladder(paper_runtime: Any) -> None:
    """Four rungs, each with the owner's exposure multiplier."""
    from stock_screener.paper_runtime import read_risk_policy

    write_risk_policy(
        paper_runtime.root,
        paper_risk_policy_v2().as_json()["limits"]
        | {
            "policy_id": "ALPHATRADER_PAPER",
            "policy_version": "V2",
            "max_gross_exposure": 1.0,
            "max_net_exposure": 1.0,
            "production_authorized": False,
        },
    )
    policy = read_risk_policy(paper_runtime.root)
    rungs = [(row.threshold, row.max_gross_multiplier) for row in policy.drawdown_bands]

    assert rungs == [(-0.05, 0.75), (-0.10, 0.50), (-0.15, 0.25), (-0.20, 0.00)]


@pytest.mark.integration
def test_an_authored_policy_omitting_a_risk_control_is_refused(paper_runtime: Any) -> None:
    """A missing limit is not an absent one.

    The whole point of refusing is that the engine would otherwise fill it from
    `EXAMPLE_POLICY_V1`, which declares itself unauthorised.
    """
    from stock_screener.paper_runtime import Code, RuntimeBindingError, read_risk_policy

    limits = dict(paper_risk_policy_v2().as_json()["limits"])
    del limits["max_portfolio_volatility"]
    write_risk_policy(
        paper_runtime.root,
        limits
        | {
            "policy_id": "ALPHATRADER_PAPER",
            "policy_version": "V2",
            "max_gross_exposure": 1.0,
            "max_net_exposure": 1.0,
            "production_authorized": False,
        },
    )

    with pytest.raises(RuntimeBindingError, match="omits") as caught:
        read_risk_policy(paper_runtime.root)

    assert caught.value.code is Code.RUNTIME_OPERATOR_INPUT_UNREADABLE


@pytest.mark.integration
def test_the_authored_policy_round_trips_the_v2_fingerprint(paper_runtime: Any) -> None:
    """What the runtime reads back is the policy the owner approved.

    Compared on the engine policy's own digest rather than field by field, so a
    field added to the artefact and not to the reader fails here.
    """
    from stock_screener.execution import fingerprint_of
    from stock_screener.paper_runtime import read_risk_policy

    approved = paper_risk_policy_v2().engine_policy()
    write_risk_policy(
        paper_runtime.root,
        paper_risk_policy_v2().as_json()["limits"]
        | {
            "policy_id": approved.policy_id,
            "policy_version": approved.policy_version,
            "max_gross_exposure": approved.max_gross_exposure,
            "max_net_exposure": approved.max_net_exposure,
            "production_authorized": False,
        },
    )

    assert fingerprint_of(read_risk_policy(paper_runtime.root).body()) == fingerprint_of(
        approved.body()
    )


# --------------------------------------------------------------------------- #
# §1 OBSERVE_ONLY is structural
# --------------------------------------------------------------------------- #


@pytest.mark.integration
def test_an_execution_slot_is_refused_in_observe_only(paper_runtime: Any) -> None:
    """The planner refuses rather than reaching the submission authority.

    Dispatch used to be on slot purpose alone, so an execution slot reached the
    venue in either mode and observation rested on the arming grant happening
    to name a matching mode. That is an authorization accident, not a guarantee.
    """
    from stock_screener.paper_operations import OperationsMode
    from stock_screener.paper_runtime import Code, RuntimeBindingError
    from stock_screener.paper_runtime.orchestration import RuntimePlanner

    def never_submit(**_kwargs: Any) -> dict[str, Any]:
        raise AssertionError("the submission authority must not be reached")

    planner = RuntimePlanner(
        root=paper_runtime.root,
        binding=paper_runtime.binding,
        slot=execution_slot(paper_runtime),
        calendar=paper_runtime.calendar,
        submit=never_submit,
        strategy=bound_strategy(paper_runtime.binding),
    )

    with pytest.raises(RuntimeBindingError, match="permits no broker mutation") as caught:
        planner(
            run_id="opsrun-observe",
            mode=OperationsMode.OBSERVE_ONLY,
            gate=None,
            account=paper_runtime.account,
            clock=paper_runtime.clock,
        )

    assert caught.value.code is Code.OPERATIONS_MODE_FORBIDS_MUTATION


@pytest.mark.integration
def test_the_submission_authority_refuses_observe_only_independently(
    paper_runtime: Any,
) -> None:
    """The second refusal, reached without the planner at all.

    Two independent checks because this is the object that touches the venue: a
    future second caller, or one that forgot the planner, must still be refused.
    """
    from stock_screener.paper_operations import OperationsMode
    from stock_screener.paper_runtime import Code, RuntimeBindingError
    from stock_screener.paper_runtime.submission import RuntimeSubmissionAuthority

    authority = RuntimeSubmissionAuthority(
        root=paper_runtime.root,
        adapter=None,
        risk_policy=None,
        risk_policy_fingerprint="",
    )

    with pytest.raises(RuntimeBindingError, match="refuses regardless of how") as caught:
        authority(
            decision=cast("Any", None),
            gate=None,
            account=paper_runtime.account,
            run_id="opsrun-direct",
            now=NOW,
            binding=paper_runtime.binding,
            mode=OperationsMode.OBSERVE_ONLY,
        )

    assert caught.value.code is Code.OPERATIONS_MODE_FORBIDS_MUTATION


@pytest.mark.integration
def test_the_mode_refusal_precedes_every_other_check(paper_runtime: Any) -> None:
    """It fires before the policy check, so it cannot be reached around.

    The authority above was built with `risk_policy=None`, which would normally
    raise `RISK_POLICY_NOT_BOUND` first. That it raises the mode refusal instead
    is what proves the check sits ahead of the mutating path rather than
    somewhere inside it.
    """
    from stock_screener.paper_operations import OperationsMode
    from stock_screener.paper_runtime import Code, RuntimeBindingError
    from stock_screener.paper_runtime.submission import RuntimeSubmissionAuthority

    authority = RuntimeSubmissionAuthority(
        root=paper_runtime.root, adapter=None, risk_policy=None, risk_policy_fingerprint=""
    )

    with pytest.raises(RuntimeBindingError) as observe:
        authority(
            decision=cast("Any", None),
            gate=None,
            account="x",
            run_id="r",
            now=NOW,
            binding=paper_runtime.binding,
            mode=OperationsMode.OBSERVE_ONLY,
        )
    with pytest.raises(RuntimeBindingError) as paper:
        authority(
            decision=cast("Any", None),
            gate=None,
            account="x",
            run_id="r",
            now=NOW,
            binding=paper_runtime.binding,
            mode=OperationsMode.EXTERNAL_PAPER,
        )

    assert observe.value.code is Code.OPERATIONS_MODE_FORBIDS_MUTATION
    assert paper.value.code is Code.RISK_POLICY_NOT_BOUND


@pytest.mark.integration
def test_both_refusals_exist_in_production(paper_runtime: Any) -> None:
    """Defence in depth, read off the code rather than assumed.

    One refusal in the planner and one in the authority, so removing either
    leaves the other standing.
    """
    import ast

    refusals: dict[str, int] = {}
    for name in ("orchestration", "submission"):
        source = (REPO_ROOT / "src" / "stock_screener" / "paper_runtime" / f"{name}.py").read_text(
            encoding="utf-8"
        )
        refusals[name] = sum(
            1
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Attribute) and node.attr == "OPERATIONS_MODE_FORBIDS_MUTATION"
        )

    # One in each, so deleting either leaves the other standing.
    assert refusals == {"orchestration": 1, "submission": 1}
