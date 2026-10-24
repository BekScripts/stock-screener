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
from decimal import Decimal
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


def _revise_again(paper_runtime: Any, **overrides: Any) -> Any:
    """A second revision over an already-revised runtime.

    Used to show that provenance resolves to the chain origin rather than to
    the immediate predecessor, and that account continuity is checked against
    the account the books belong to.
    """
    mapping = full_mapping()
    universe = fractionable_universe(mapping)
    capability = deployment_capability(mapping, universe)
    strategy = CompounderMonthlyFractionableStrategy(universe)
    grant = StrategyDeploymentAuthorizationV2(
        authorization_id="TEST_GRANT_V2_SECOND",
        strategy_id=strategy.strategy_id,
        strategy_version=strategy.strategy_version,
        strategy_fingerprint=strategy.fingerprint(),
        deployment_universe_version=DEPLOYMENT_UNIVERSE_VERSION,
        deployment_universe_fingerprint=universe.fingerprint(),
        code_commit="9ef7151",
        created_at=NOW,
    )
    settings: dict[str, Any] = {
        "root": paper_runtime.root,
        "strategy": strategy,
        "authorization": grant,
        "risk_policy": paper_risk_policy_v2(),
        "mapping": mapping,
        "universe": universe,
        "capability": capability,
        "account_binding_fingerprint": paper_runtime.account,
        "account_identity": account_identity(),
        "reason": "a second reviewed revision",
        "now": "2026-11-03T14:35:00+00:00",
        "code_commit": "9ef7151",
        "confirmed": True,
    }
    settings.update(overrides)
    return revise_deployment(**settings)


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


DECISION_SESSION = "2026-10-30"
EXECUTION_SESSION = "2026-11-02"


def _frozen_decision(paper_runtime: Any) -> Any:
    """A decision the fixture's bound strategy could have made.

    Built through the installed strategy so its fingerprint matches the binding
    — `_execute` re-verifies that, and a hand-made fingerprint would be refused
    for the wrong reason.
    """
    from stock_screener.portfolio_risk import SecurityIdentity
    from stock_screener.strategies import StrategyInputBundle, StrategyInputRecord

    bundle = StrategyInputBundle(
        as_of=DECISION_SESSION,
        score_version="COMPOUNDER_V1_2",
        universe_fingerprint="u" * 64,
        records=tuple(
            StrategyInputRecord(
                identity=SecurityIdentity(kind="COMPANY", identity_id=index),
                final_score=90.0 - index,
                scoring_status="SCORED",
                freshness="CURRENT",
                score_date=DECISION_SESSION,
                score_version="COMPOUNDER_V1_2",
                calculated_at="2026-10-30T07:40:00+00:00",
                source_fingerprint=f"fp-{index}",
            )
            for index in (1, 2, 3)
        ),
    )
    return bound_strategy(paper_runtime.binding).decide(
        bundle, session=DECISION_SESSION, calendar=paper_runtime.calendar
    )


class _PermissiveGate:
    """A gate that permits every order, so the status transition is isolated."""

    def require(self, *, context: str, expected_account: str) -> None:
        """Permit."""


def _execute_once(
    paper_runtime: Any,
    *,
    submitted: int,
    filled: int,
    calls: list[int],
    reuse_existing: bool = False,
) -> dict[str, Any]:
    """Drive one execution run with a stubbed submission authority.

    The authority is stubbed because what is under test is the decision's
    status after submission, not the submission itself. Everything else — the
    planner, the store, the state machine — is production.
    """
    from stock_screener.paper_operations import OperationsMode
    from stock_screener.paper_runtime import (
        DecisionStatus,
        PersistedStrategyDecision,
        StrategyDecisionStore,
    )
    from stock_screener.paper_runtime.orchestration import RuntimePlanner

    store = StrategyDecisionStore(paper_runtime.root)
    if store.latest() is None:
        store.record(
            PersistedStrategyDecision(
                decision=_frozen_decision(paper_runtime),
                status=DecisionStatus.PENDING_EXECUTION,
                runtime_id=paper_runtime.binding.runtime_id,
                strategy_authorization_fingerprint=(
                    paper_runtime.binding.strategy_authorization_fingerprint
                ),
                recorded_at="2026-10-30T20:00:00+00:00",
            )
        )

    def submit(**_kwargs: Any) -> dict[str, Any]:
        calls.append(1)
        return {
            "orders_submitted": submitted,
            "orders_filled": filled,
            "planned_orders": submitted,
            "external_mutations": submitted,
        }

    planner = RuntimePlanner(
        root=paper_runtime.root,
        binding=paper_runtime.binding,
        slot=execution_slot(paper_runtime),
        calendar=paper_runtime.calendar,
        submit=submit,
        strategy=bound_strategy(paper_runtime.binding),
    )
    first = planner(
        run_id="opsrun-exec",
        mode=OperationsMode.EXTERNAL_PAPER,
        gate=_PermissiveGate(),
        account=paper_runtime.account,
        clock=paper_runtime.clock,
    )
    if not reuse_existing:
        return first
    return planner(
        run_id="opsrun-exec",
        mode=OperationsMode.EXTERNAL_PAPER,
        gate=_PermissiveGate(),
        account=paper_runtime.account,
        clock=paper_runtime.clock,
    )


def _submitted_record(paper_runtime: Any, *, submitted: int, filled: int) -> Any:
    """Run one execution and return the decision as the store now holds it."""
    from stock_screener.paper_runtime import StrategyDecisionStore

    _execute_once(paper_runtime, submitted=submitted, filled=filled, calls=[])
    record = StrategyDecisionStore(paper_runtime.root).latest()
    assert record is not None
    return record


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


# --------------------------------------------------------------------------- #
# §7 submitting is not executing
# --------------------------------------------------------------------------- #


@pytest.mark.integration
def test_a_submitted_decision_whose_fills_are_short_stays_non_terminal(
    paper_runtime: Any,
) -> None:
    """The defect: completion was declared the moment submission returned.

    `EXECUTION_COMPLETED` is terminal, so a decision whose venue orders had not
    all filled dropped out of `pending()` and nothing could return to settle
    them. A partial or delayed fill was simply lost from the recovery path.
    """
    from stock_screener.paper_runtime import DecisionStatus

    record = _submitted_record(paper_runtime, submitted=2, filled=1)

    assert record.status is DecisionStatus.EXECUTION_SUBMITTED
    assert record.status.is_terminal is False
    assert record.status.awaits_settlement is True


@pytest.mark.integration
def test_a_submitted_decision_is_still_pending(paper_runtime: Any) -> None:
    """It stays visible to the store that a recovery pass reads."""
    from stock_screener.paper_runtime.decisions import StrategyDecisionStore

    _submitted_record(paper_runtime, submitted=2, filled=1)
    pending = StrategyDecisionStore(paper_runtime.root).pending()

    assert pending is not None
    assert pending.status.awaits_settlement is True


@pytest.mark.integration
def test_a_fully_filled_decision_completes(paper_runtime: Any) -> None:
    """Completion still means completion — when the fills are in the book."""
    from stock_screener.paper_runtime import DecisionStatus

    record = _submitted_record(paper_runtime, submitted=2, filled=2)

    assert record.status is DecisionStatus.EXECUTION_COMPLETED
    assert record.status.is_terminal is True


@pytest.mark.integration
def test_a_run_that_submitted_nothing_completes(paper_runtime: Any) -> None:
    """A risk-constrained or already-at-target run has no fills to settle."""
    from stock_screener.paper_runtime import DecisionStatus

    record = _submitted_record(paper_runtime, submitted=0, filled=0)

    assert record.status is DecisionStatus.EXECUTION_COMPLETED


@pytest.mark.integration
def test_re_executing_a_submitted_decision_submits_nothing(paper_runtime: Any) -> None:
    """And says which case it is, rather than claiming a missed window.

    Reporting `DECISION_EXECUTION_WINDOW_MISSED` would be false: the window was
    not missed, the fills have not settled. Saying so is what lets an operator
    tell a stuck settlement from a late run.
    """
    calls: list[int] = []
    outcome = _execute_once(paper_runtime, submitted=2, filled=1, calls=calls, reuse_existing=True)

    assert len(calls) == 1
    assert outcome["strategy_outcome"] == "ALREADY_SUBMITTED_AWAITING_SETTLEMENT"
    assert outcome["orders_submitted"] == 0


@pytest.mark.integration
def test_a_submitted_decision_can_never_return_to_started(paper_runtime: Any) -> None:
    """Orders already at the venue are never submitted a second time."""
    from stock_screener.paper_runtime.decisions import (
        DECISION_TRANSITIONS,
        DecisionStatus,
    )

    allowed = DECISION_TRANSITIONS[DecisionStatus.EXECUTION_SUBMITTED]

    assert DecisionStatus.EXECUTION_STARTED not in allowed
    assert DecisionStatus.PENDING_EXECUTION not in allowed
    assert allowed == frozenset(
        {DecisionStatus.EXECUTION_COMPLETED, DecisionStatus.EXECUTION_MISSED}
    )


# --------------------------------------------------------------------------- #
# §5 an unresolved submission stops the batch
# --------------------------------------------------------------------------- #


@pytest.mark.integration
@pytest.mark.parametrize(
    ("outcome", "settles"),
    [
        ("REMOTE_CONFIRMED", True),
        ("REMOTE_REJECTED", True),
        ("NOT_SUBMITTED", True),
        ("REMOTE_STATE_UNKNOWN", False),
        ("SUBMISSION_INTENT_DURABLE", False),
        ("SOMETHING_THIS_BUILD_HAS_NEVER_HEARD_OF", False),
    ],
)
def test_only_a_settled_outcome_lets_the_batch_continue(outcome: str, settles: bool) -> None:
    """Read from the protocol's own verdict, not from whether an id came back.

    An unrecognised outcome counts as unsettled: a value this build does not
    know is precisely the case where continuing would be a guess.
    """
    from stock_screener.paper_runtime.submission import _submission_is_settled

    assert _submission_is_settled({"outcome": outcome}) is settles


@pytest.mark.integration
def test_the_halt_is_reported_with_the_order_that_caused_it() -> None:
    """An operator has to be able to tell which order is unresolved."""
    import ast

    source = (REPO_ROOT / "src" / "stock_screener" / "paper_runtime" / "submission.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source)
    breaks = [node for node in ast.walk(tree) if isinstance(node, ast.Break)]

    assert "halted_on_unresolved_order" in source
    # Exactly one break in the submission loop: the unresolved-outcome halt.
    assert len(breaks) == 1


@pytest.mark.integration
def test_a_halted_batch_leaves_the_decision_unable_to_resubmit(
    paper_runtime: Any,
) -> None:
    """The halt and the non-terminal state compose.

    Breaking the loop rather than raising is what lets the decision settle to
    EXECUTION_SUBMITTED, and that state cannot return to EXECUTION_STARTED — so
    the order the venue may already hold is never sent again.
    """
    from stock_screener.paper_runtime import DecisionStatus
    from stock_screener.paper_runtime.decisions import DECISION_TRANSITIONS

    record = _submitted_record(paper_runtime, submitted=1, filled=0)

    assert record.status is DecisionStatus.EXECUTION_SUBMITTED
    assert (
        DecisionStatus.EXECUTION_STARTED
        not in DECISION_TRANSITIONS[DecisionStatus.EXECUTION_SUBMITTED]
    )


# --------------------------------------------------------------------------- #
# §6 unknown remote state is derived, never asserted
# --------------------------------------------------------------------------- #


@pytest.mark.integration
def test_remote_state_unknown_is_not_a_literal() -> None:
    """It was `False` in the source. Evidence for it sat on disk unread."""
    import ast

    source = (REPO_ROOT / "src" / "stock_screener" / "paper_runtime" / "environment.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source)
    literals = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Dict)
        for key, value in zip(node.keys, node.values, strict=False)
        if isinstance(key, ast.Constant)
        and key.value == "remote_state_unknown"
        and isinstance(value, ast.Constant)
    ]

    assert literals == []


@pytest.mark.integration
def test_an_intent_without_a_resolution_is_unresolved(tmp_path: Path) -> None:
    """The log's own semantics: an intent is written before the request.

    A resolution is written only once the venue's answer settles the question,
    so an intent with no resolution is precisely an unresolved remote state.
    """
    from stock_screener.execution import OrderSide
    from stock_screener.execution.external import (
        SubmissionIntent,
        SubmissionIntentLog,
        SubmissionOutcome,
    )

    log = SubmissionIntentLog(tmp_path / "submissions")
    log.record_intent(
        SubmissionIntent(
            order_id="ord-1",
            client_order_id="cid-1",
            execution_plan_id="PLAN-1",
            binding_fingerprint="a" * 64,
            symbol="AAA",
            side=OrderSide.BUY,
            quantity=Decimal("1.5"),
            recorded_at=NOW,
        )
    )

    assert log.unresolved_intents() == ("cid-1",)

    log.record_resolution(
        client_order_id="cid-1",
        outcome=SubmissionOutcome.REMOTE_CONFIRMED,
        remote_order_id="venue-1",
        detail="",
    )

    assert log.unresolved_intents() == ()


@pytest.mark.integration
def test_an_unsettled_resolution_leaves_the_intent_unresolved(tmp_path: Path) -> None:
    """`REMOTE_STATE_UNKNOWN` writes no resolution, so it stays unresolved.

    That is the behaviour the log already had, and it is what makes the derived
    flag trustworthy rather than a second opinion.
    """
    from stock_screener.execution import OrderSide
    from stock_screener.execution.external import (
        SubmissionIntent,
        SubmissionIntentLog,
        SubmissionOutcome,
    )

    log = SubmissionIntentLog(tmp_path / "submissions")
    log.record_intent(
        SubmissionIntent(
            order_id="ord-1",
            client_order_id="cid-1",
            execution_plan_id="PLAN-1",
            binding_fingerprint="a" * 64,
            symbol="AAA",
            side=OrderSide.BUY,
            quantity=Decimal("1.5"),
            recorded_at=NOW,
        )
    )
    written = log.record_resolution(
        client_order_id="cid-1",
        outcome=SubmissionOutcome.REMOTE_STATE_UNKNOWN,
        remote_order_id="",
        detail="the POST timed out",
    )

    assert written is None
    assert log.unresolved_intents() == ("cid-1",)


@pytest.mark.integration
def test_a_runtime_with_an_unresolved_submission_may_not_execute(
    paper_runtime: Any,
) -> None:
    """A clean verdict there is what would let the next run submit over it."""
    from stock_screener.execution import OrderSide
    from stock_screener.execution.external import SubmissionIntent, SubmissionIntentLog
    from stock_screener.paper_runtime.environment import (
        AlphaTraderPaperOperationsEnvironment,
    )

    SubmissionIntentLog(paper_runtime.root / "submissions").record_intent(
        SubmissionIntent(
            order_id="ord-1",
            client_order_id="cid-1",
            execution_plan_id="PLAN-1",
            binding_fingerprint=paper_runtime.account,
            symbol="AAA",
            side=OrderSide.BUY,
            quantity=Decimal("1.5"),
            recorded_at=NOW,
        )
    )
    environment = AlphaTraderPaperOperationsEnvironment(
        root=paper_runtime.root, binding=paper_runtime.binding
    )

    assert environment._unresolved_submissions() == ("cid-1",)


@pytest.mark.integration
def test_the_journal_comparison_gap_is_named_rather_than_implied() -> None:
    """What is *not* reconciled is stated in the report.

    The reviewed three-way comparison needs the submitted orders and their
    filled quantities. This runtime retains neither — the execution journal
    records no quantity of its own by design — so wiring it needs a durable
    order record first. Saying so beats a report that looks complete.
    """
    source = (REPO_ROOT / "src" / "stock_screener" / "paper_runtime" / "environment.py").read_text(
        encoding="utf-8"
    )

    assert "NOT_AVAILABLE_REQUIRES_DURABLE_ORDER_RECORD" in source


# --------------------------------------------------------------------------- #
# §3 the routing map is pinned
# --------------------------------------------------------------------------- #


@pytest.mark.integration
def test_the_v4_binding_pins_the_routing_map(paper_runtime: Any) -> None:
    """The one deployment artefact that had no binding field.

    `_require_deployment_authority` cross-checked claims recorded *inside* the
    universe and capability. The routing map — what the adapter turns an
    identity into a venue symbol with — was loaded unverified.
    """
    from stock_screener.paper_runtime import read_symbol_mapping, symbol_mapping_fingerprint

    binding = author_v4(paper_runtime)
    authored = read_symbol_mapping(paper_runtime.root)

    assert binding.symbol_mapping_fingerprint == symbol_mapping_fingerprint(authored)
    assert binding.symbol_mapping_fingerprint


@pytest.mark.integration
def test_a_rerouted_symbol_is_refused(paper_runtime: Any) -> None:
    """The attack the gap allowed: one holding pointed at another ticker.

    Every other fingerprint — universe, capability, mapping-of-record,
    identity — still matches, because none of them covers this file.
    """
    from stock_screener.paper_runtime import Code, RuntimeBindingError, read_symbol_mapping

    binding = author_v4(paper_runtime)
    path = paper_runtime.root / "runtime" / "symbol_mapping.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["symbols"][0]["symbol"] = "ZZZ"
    path.write_text(json.dumps(body), encoding="utf-8")

    with pytest.raises(RuntimeBindingError, match="digests to") as caught:
        read_symbol_mapping(
            paper_runtime.root, expected_fingerprint=binding.symbol_mapping_fingerprint
        )

    assert caught.value.code is Code.RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH


@pytest.mark.integration
def test_a_changed_fractionability_declaration_is_refused(paper_runtime: Any) -> None:
    """Fractionability is part of routing, so it is part of the digest."""
    from stock_screener.paper_runtime import RuntimeBindingError, read_symbol_mapping

    binding = author_v4(paper_runtime)
    path = paper_runtime.root / "runtime" / "symbol_mapping.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["symbols"][-1]["fractionable"] = True
    path.write_text(json.dumps(body), encoding="utf-8")

    with pytest.raises(RuntimeBindingError, match="digests to"):
        read_symbol_mapping(
            paper_runtime.root, expected_fingerprint=binding.symbol_mapping_fingerprint
        )


@pytest.mark.integration
def test_production_pins_the_routing_map_against_the_binding() -> None:
    """Read off the composition root: the pin is passed, not merely available."""
    import ast

    tree = ast.parse(
        (REPO_ROOT / "src" / "stock_screener" / "paper_runtime" / "composition.py").read_text(
            encoding="utf-8"
        )
    )
    pinned = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", "") == "read_symbol_mapping"
        and any(keyword.arg == "expected_fingerprint" for keyword in node.keywords)
    ]

    # Exactly one load, and it passes the pin rather than merely having it
    # available.
    assert len(pinned) == 1


@pytest.mark.integration
def test_one_definition_digests_the_routing_map() -> None:
    """Two digests of the same artefact would disagree and read as tamper."""
    import ast

    source = (REPO_ROOT / "src" / "stock_screener" / "paper_runtime" / "rebind.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source)
    helper = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "_authored_symbol_mapping_fingerprint"
    )
    called = {
        getattr(node.func, "attr", "") or getattr(node.func, "id", "")
        for node in ast.walk(helper)
        if isinstance(node, ast.Call)
    }

    assert "symbol_mapping_fingerprint" in called
    assert "fingerprint_of" not in called


@pytest.mark.integration
def test_a_v1_root_needs_no_routing_map_pin(paper_runtime: Any) -> None:
    """Additive: a binding naming no pin loads the map as it always did."""
    from stock_screener.paper_runtime import read_symbol_mapping

    write_symbol_mapping(
        paper_runtime.root,
        [{"kind": "COMPANY", "identity_id": 1, "symbol": "AAA", "fractionable": True}],
    )

    assert read_symbol_mapping(paper_runtime.root) is not None


# --------------------------------------------------------------------------- #
# §4 and §9 account continuity and origin provenance
# --------------------------------------------------------------------------- #


@pytest.mark.integration
def test_a_revision_refuses_an_identity_for_another_account(paper_runtime: Any) -> None:
    """§4. The identity was recorded without being checked at all.

    The composition-time check compares it to the *configured* venue, which
    passes whenever configuration points at the same wrong account. So the
    transition has to compare it to the account the books already belong to.
    """
    from stock_screener.execution.external import (
        BrokerEnvironment,
        ExternalBrokerAccountIdentity,
        account_fingerprint,
    )
    from stock_screener.paper_runtime import Code, RuntimeBindingError

    author_v4(paper_runtime)
    other = ExternalBrokerAccountIdentity(
        provider="ALPACA",
        environment=BrokerEnvironment.PAPER,
        account_fingerprint_hex=account_fingerprint("paper-account-9"),
    )

    with pytest.raises(RuntimeBindingError, match="never changes the account") as caught:
        _revise_again(paper_runtime, account_identity=other)

    assert caught.value.code is Code.RUNTIME_REBIND_REFUSED


@pytest.mark.integration
def test_the_bootstrap_digest_comes_from_the_chain_origin(paper_runtime: Any) -> None:
    """§9. A mid-chain hop is not the binding these books were opened under.

    On V1 -> V4 -> V4 the second revision's predecessor is a V4 binding whose
    `account_binding_fingerprint` is what *that* rebind bound. Taking it would
    let provenance drift one hop at a time.
    """
    first = author_v4(paper_runtime)
    second = _revise_again(paper_runtime)
    origin = paper_runtime.binding.account_binding_fingerprint

    assert first.bootstrap_account_binding_fingerprint == origin
    assert second.bootstrap_account_binding_fingerprint == origin


@pytest.mark.integration
def test_the_bootstrap_digest_is_never_recomputed() -> None:
    """Provenance is read, never re-derived under today's capabilities."""
    import ast

    tree = ast.parse(
        (REPO_ROOT / "src" / "stock_screener" / "paper_runtime" / "rebind.py").read_text(
            encoding="utf-8"
        )
    )
    helper = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "_bootstrap_account_digest"
    )
    called = {
        getattr(node.func, "attr", "") or getattr(node.func, "id", "")
        for node in ast.walk(helper)
        if isinstance(node, ast.Call)
    }

    assert not called & {"binding_fingerprint", "account_fingerprint", "paper"}
    assert "require" in called
