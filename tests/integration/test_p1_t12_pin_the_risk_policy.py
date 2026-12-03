"""P1-T12 — composition pins the risk policy to the approved policy the binding names.

The V4 runtimes here are built by the production chain, not assembled by hand:
P1-T3's `stage_deployment` stages a temporary V1 runtime's deployment (the
venue's answer supplied as evidence, so no network is involved), P1-T11's
`draft_grant` and `write_grant` grant the staged universe, and P1-T4's
`deployment-install --confirm` installs it through Typer's runner. Composition
is then driven through `compose_operations` with a scripted HTTP client under
the real transport.

The seams replaced are the settings, the git commit and the HTTP client.
Nothing reaches a network, a real runtime root or a research database.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from stock_screener.execution import fingerprint_of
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
    Code,
    RuntimeBindingError,
    VenueEvidence,
    active_binding,
    authored_risk_policy_body,
    draft_grant,
    fractionable_universe,
    mapping_from_evidence,
    operator_input_status,
    paper_risk_policy,
    paper_risk_policy_v2,
    read_risk_policy,
    stage_deployment,
    write_grant,
    write_risk_policy,
    write_symbol_mapping,
)
from stock_screener.paper_runtime.deployment_plan import (
    REVIEWED_DEPLOYMENT_UNIVERSE,
    REVIEWED_INSTRUMENT_MAPPING,
    REVIEWED_RISK_POLICY,
    REVIEWED_STRATEGY_AUTHORIZATION,
    SOURCE_UNIVERSE,
)

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
REPO_REVIEWED = REPO_ROOT / "docs" / "reference" / "deployment"
PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
AS_OF = "2026-08-26"
STAGED_AT = "2026-12-02T14:00:00+00:00"
GRANTED_AT = "2026-12-03T15:30:00+00:00"
DECISION_NOW = "2026-10-30T20:00:30+00:00"
MISMATCH = Code.RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH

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

#: One limit of the approved policy each, and a value it does not have. The
#: last four are loss controls `fingerprint_of(policy.body())` leaves out, so
#: they show the pin compares the digest that covers every limit.
ONE_LIMIT_EDITS: dict[str, Any] = {
    "max_position_weight": 0.03,
    "min_cash_weight": 0.0,
    "max_trade_notional_weight": 0.05,
    "max_portfolio_volatility": 0.40,
    "max_trade_adv_fraction": 0.01,
    "correlation_threshold": 0.95,
    "drawdown_bands": [[-0.05, 0.75, "drawdown>=5%"], [-0.20, 0.0, "drawdown>=20%"]],
}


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


@dataclass(frozen=True)
class NamedPolicy:
    """A binding reduced to the one field the risk-policy pin reads."""

    risk_policy_fingerprint: str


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


def compose(runtime: Any) -> Any:
    """The production composition for the decision slot, over a scripted network."""
    from stock_screener.paper_operations import OperationsMode
    from stock_screener.paper_runtime import compose_operations

    runtime.clock.set(DECISION_NOW)
    slot = runtime.schedule.slot_for(DECISION_NOW)
    assert slot is not None
    return compose_operations(
        settings=FakeSettings(),
        root=runtime.root,
        binding=active_binding(runtime.root),
        slot=slot,
        schedule=runtime.schedule,
        calendar=runtime.calendar,
        mode=OperationsMode.EXTERNAL_PAPER,
        clock=runtime.clock,
        code_commit="3e254a2",
        client=httpx.Client(
            base_url=PAPER,
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
            timeout=5.0,
        ),
        marks={},
    )


def readiness(runtime: Any) -> dict[str, Any]:
    """The production composition's own verdict on the root, with no network."""
    from stock_screener.paper_operations import OperationsMode
    from stock_screener.paper_runtime import composition_readiness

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


def edit(root: Path, name: str, **changes: Any) -> None:
    """Change fields of an installed runtime artefact, as a hand edit would."""
    path = root / "runtime" / name
    body = json.loads(path.read_text(encoding="utf-8"))
    body.update(changes)
    path.write_text(json.dumps(body, indent=2), encoding="utf-8")


def pin_for(binding: Any, *, root: Path) -> str:
    """The engine digest the bound risk policy must have.

    Imported here rather than at module level, so this module still collects
    on a build without the pin and its composition tests fail on the outcome.
    """
    from stock_screener.paper_runtime import bound_risk_policy_fingerprint

    return str(bound_risk_policy_fingerprint(binding, root=root))


def approved_engine_digest() -> str:
    """The engine digest of the policy the deployment install binds."""
    return str(paper_risk_policy_v2().engine_policy().fingerprint())


def tree_digest(root: Path) -> str:
    """A digest of every file's path and bytes under a directory."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


# --------------------------------------------------------------------------- #
# AC1 — a policy edited by one limit is refused at composition, naming both
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("limit", sorted(ONE_LIMIT_EDITS))
def test_a_v4_policy_edited_by_one_limit_is_refused_at_composition(
    installed: Any, limit: str
) -> None:
    edit(installed.root, "risk_policy.json", **{limit: ONE_LIMIT_EDITS[limit]})

    with pytest.raises(RuntimeBindingError) as caught:
        compose(installed)

    assert caught.value.code is MISMATCH


def test_the_refusal_names_the_authored_and_the_bound_digests(installed: Any) -> None:
    edit(installed.root, "risk_policy.json", max_position_weight=0.03)
    authored = read_risk_policy(installed.root).fingerprint()

    with pytest.raises(RuntimeBindingError) as caught:
        compose(installed)

    assert authored != approved_engine_digest()
    assert f"digests to {authored[:16]}…" in str(caught.value)
    assert f"names digests to {approved_engine_digest()[:16]}…" in str(caught.value)


def test_a_refused_composition_writes_nothing_to_the_runtime(installed: Any) -> None:
    edit(installed.root, "risk_policy.json", max_position_weight=0.03)
    before = tree_digest(installed.root)

    with pytest.raises(RuntimeBindingError, match="RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH"):
        compose(installed)

    assert tree_digest(installed.root) == before


# --------------------------------------------------------------------------- #
# AC2 — the bound policy composes exactly as before
# --------------------------------------------------------------------------- #


def test_a_v4_runtime_with_the_bound_policy_composes(installed: Any) -> None:
    composition = compose(installed)
    try:
        policy = composition.submit.risk_policy
    finally:
        composition.close()

    assert policy.fingerprint() == approved_engine_digest()


def test_the_authority_records_the_digest_it_recorded_before(installed: Any) -> None:
    composition = compose(installed)
    try:
        recorded = composition.submit.risk_policy_fingerprint
    finally:
        composition.close()

    assert recorded == fingerprint_of(paper_risk_policy_v2().engine_policy().body())


def test_the_installed_runtime_is_ready(installed: Any) -> None:
    report = readiness(installed)

    assert report["ready"] is True, report["detail"]
    assert report["operator_inputs"]["refused"] == []


# --------------------------------------------------------------------------- #
# AC3 — a V1 runtime is unpinned by design
# --------------------------------------------------------------------------- #


def test_a_v1_runtime_composes_with_any_authored_policy(paper_runtime: Any) -> None:
    body = authored_risk_policy_body(paper_risk_policy_v2().engine_policy())
    write_risk_policy(paper_runtime.root, {**body, "max_position_weight": 0.5})
    write_symbol_mapping(
        paper_runtime.root,
        [{"kind": "COMPANY", "identity_id": 1, "symbol": "AAA", "fractionable": True}],
    )

    composition = compose(paper_runtime)
    try:
        policy = composition.submit.risk_policy
    finally:
        composition.close()

    assert active_binding(paper_runtime.root).version == "PAPER_OPERATIONS_RUNTIME_BINDING_V1"
    assert policy.max_position_weight == 0.5


def test_a_v1_binding_names_no_risk_policy_pin(paper_runtime: Any) -> None:
    assert pin_for(paper_runtime.binding, root=paper_runtime.root) == ""


# --------------------------------------------------------------------------- #
# AC4 — readiness and the input status report the mismatch
# --------------------------------------------------------------------------- #


def test_composition_readiness_reports_the_mismatched_policy(installed: Any) -> None:
    edit(installed.root, "risk_policy.json", max_position_weight=0.03)

    report = readiness(installed)

    assert report["ready"] is False
    assert "RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH" in report["detail"]
    assert report["operator_inputs"]["refused"] == ["RISK_POLICY"]
    assert report["operator_inputs"]["complete"] is False


def test_operator_input_status_reports_the_mismatched_policy(installed: Any) -> None:
    edit(installed.root, "risk_policy.json", max_position_weight=0.03)

    status = operator_input_status(
        installed.root,
        binding_version=RUNTIME_BINDING_V4_VERSION,
        binding=active_binding(installed.root),
    )

    assert status.refused == ("RISK_POLICY",)
    assert status.complete is False
    assert any(
        line.startswith("RISK_POLICY: RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH")
        for line in status.detail
    )


def test_operator_input_status_reports_a_mismatched_mapping_the_same_way(
    installed: Any,
) -> None:
    edit(
        installed.root,
        "symbol_mapping.json",
        symbols=[{"kind": "COMPANY", "identity_id": 1, "symbol": "ZZZ", "fractionable": True}],
    )

    status = operator_input_status(
        installed.root,
        binding_version=RUNTIME_BINDING_V4_VERSION,
        binding=active_binding(installed.root),
    )

    assert status.refused == ("SYMBOL_MAPPING",)
    assert status.complete is False


def test_operator_input_status_reports_nothing_refused_for_the_bound_policy(
    installed: Any,
) -> None:
    status = operator_input_status(
        installed.root,
        binding_version=RUNTIME_BINDING_V4_VERSION,
        binding=active_binding(installed.root),
    )

    assert status.refused == ()
    assert status.complete is True


def test_operator_input_status_without_a_binding_still_reports_presence_only(
    installed: Any,
) -> None:
    edit(installed.root, "risk_policy.json", max_position_weight=0.03)

    status = operator_input_status(installed.root, binding_version=RUNTIME_BINDING_V4_VERSION)

    assert status.refused == ()
    assert status.complete is True


# --------------------------------------------------------------------------- #
# The digest the pin compares, and the approvals it can resolve
# --------------------------------------------------------------------------- #


def test_the_binding_records_the_approvals_digest_not_the_files(installed: Any) -> None:
    binding = active_binding(installed.root)
    engine = paper_risk_policy_v2().engine_policy()

    assert binding.risk_policy_fingerprint == paper_risk_policy_v2().fingerprint()
    assert binding.risk_policy_fingerprint != engine.fingerprint()
    assert binding.risk_policy_fingerprint != fingerprint_of(engine.body())


def test_the_pin_is_the_approved_policys_engine_digest(installed: Any) -> None:
    pin = pin_for(active_binding(installed.root), root=installed.root)

    assert pin == approved_engine_digest()
    assert pin == read_risk_policy(installed.root).fingerprint()


def test_a_binding_naming_a_policy_this_build_does_not_ship_is_refused(tmp_path: Path) -> None:
    with pytest.raises(RuntimeBindingError) as caught:
        pin_for(NamedPolicy("d" * 64), root=tmp_path)

    assert caught.value.code is MISMATCH
    assert "not an approved paper policy this build ships" in str(caught.value)


@pytest.mark.parametrize("substitute", [190, 50])
def test_under_the_earlier_approval_its_declared_substitute_is_read_from_the_file(
    paper_runtime: Any, substitute: int
) -> None:
    # `paper_risk_policy()` declares `max_positions` unrepresentable: the owner's
    # NO CAP could not be held by its engine, an operator states a substitute,
    # and no binding records it. That one field follows the file.
    earlier = NamedPolicy(paper_risk_policy().fingerprint())
    engine = paper_risk_policy().engine_policy(max_positions=substitute)
    write_risk_policy(paper_runtime.root, authored_risk_policy_body(engine))

    pin = pin_for(earlier, root=paper_runtime.root)

    assert pin == engine.fingerprint()


def test_under_the_earlier_approval_any_other_edited_limit_is_refused(
    paper_runtime: Any,
) -> None:
    earlier = NamedPolicy(paper_risk_policy().fingerprint())
    body = authored_risk_policy_body(paper_risk_policy().engine_policy(max_positions=190))
    write_risk_policy(paper_runtime.root, {**body, "max_position_weight": 0.03})

    with pytest.raises(RuntimeBindingError) as caught:
        read_risk_policy(
            paper_runtime.root,
            expected_fingerprint=pin_for(earlier, root=paper_runtime.root),
        )

    assert caught.value.code is MISMATCH
