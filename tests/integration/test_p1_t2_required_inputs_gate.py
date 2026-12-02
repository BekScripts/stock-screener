"""P1-T2 — the required-inputs gate checks what a decision run actually reads.

Production never set `score_as_of`, so `required_inputs()` returned an empty
tuple and `REQUIRED_INPUTS_PRESENT` / `REQUIRED_INPUTS_FRESH` passed over
nothing. These tests drive the production composition root and the real
coordinator against a temporary runtime root and an in-memory database:

- a decision slot declares its session's stored score cross-section, read
  through the same reader the strategy is handed;
- the cross-section is fresh only for that session — no seconds window;
- a run that declares no inputs says so in its health record.

Nothing here touches a real runtime root, a research database or a venue.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from pydantic import SecretStr

from stock_screener.paper_operations import (
    Code,
    OperationsMode,
    SessionFreshnessPolicy,
)
from stock_screener.paper_runtime import write_risk_policy, write_symbol_mapping
from stock_screener.paper_runtime.composition import compose_operations
from stock_screener.paper_runtime.decisions import StrategyDecisionStore
from stock_screener.strategies import load_bundle

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from sqlalchemy.orm import Session

PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
DECISION_SESSION = "2026-10-30"
DECISION_NOW = "2026-10-30T20:00:30+00:00"
#: 12:00 New York on a non-decision session, inside the observation window.
OBSERVATION_NOW = "2026-10-29T16:05:00+00:00"
#: 09:35 New York on the session after the month-end decision.
EXECUTION_NOW = "2026-11-02T14:35:00+00:00"
SYMBOLS: dict[int, str] = {1: "AAA", 2: "BBB", 3: "CCC"}
INPUT_NAME = "compounder_score_cross_section"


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


@dataclass
class ScriptedVenue:
    """A scripted Alpaca PAPER endpoint for a clean, empty account."""

    calls: list[dict[str, Any]] = field(default_factory=list)

    def client(self) -> httpx.Client:
        """An HTTP client whose network is this script."""
        return httpx.Client(
            base_url=PAPER, transport=httpx.MockTransport(self._handle), timeout=5.0
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        """Answer one read; a clean account holds nothing."""
        body = json.loads(request.content) if request.content else {}
        self.calls.append({"method": request.method, "path": request.url.path, "json": body})
        if request.url.path == "/v2/account":
            return httpx.Response(
                200,
                json={
                    "id": ACCOUNT_ID,
                    "account_number": "PA123",
                    "status": "ACTIVE",
                    "cash": "100000.00",
                    "equity": "100000.00",
                    "buying_power": "100000.00",
                    "portfolio_value": "100000.00",
                    "trading_blocked": False,
                    "account_blocked": False,
                    "pattern_day_trader": False,
                },
            )
        if request.url.path in {"/v2/positions", "/v2/orders"}:
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={})


def author_operator_inputs(root: Path) -> None:
    """Author the risk policy and symbol mapping a V1 runtime needs to compose."""
    write_risk_policy(
        root,
        {
            "policy_id": "ALPHATRADER_PAPER",
            "policy_version": "V2",
            "max_gross_exposure": 1.0,
            "max_net_exposure": 1.0,
            "max_position_weight": 1.0,
            "max_positions": 50,
            "min_cash_weight": 0.0,
            "construction_mode": "PRESERVE_ABSOLUTE_WEIGHTS",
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
            {"kind": "COMPANY", "identity_id": key, "symbol": value, "fractionable": True}
            for key, value in SYMBOLS.items()
        ],
    )


def store_cross_section(db: Session, *, score_date: date, count: int = 21) -> None:
    """Write one session's score snapshots, as the scoring pass would."""
    from data_access import Company, ScoreSnapshot

    for index in range(1, count + 1):
        if db.get(Company, index) is None:
            db.add(Company(id=index, ticker=f"T{index}", name=f"Co {index}"))
        db.add(
            ScoreSnapshot(
                company_id=index,
                score_date=score_date,
                score_version="COMPOUNDER_V1_2",
                scoring_status="SCORED",
                final_score=90.0 - index,
                freshness="CURRENT",
                calculated_at=datetime(
                    score_date.year, score_date.month, score_date.day, 7, 40, tzinfo=UTC
                ),
                coverage="MARKET",
            )
        )
    db.flush()


def stored_reader(db: Session) -> Callable[[str], Any]:
    """The production reader's behaviour over a test database."""

    def read(session: str) -> Any:
        return load_bundle(db, score_date=date.fromisoformat(session))

    return read


def composed(paper_runtime: Any, *, now: str, bundle_for: Any) -> Any:
    """Build one run through the production composition root."""
    author_operator_inputs(paper_runtime.root)
    paper_runtime.clock.set(now)
    slot = paper_runtime.schedule.slot_for(now)
    assert slot is not None, f"no slot is open at {now}"
    return compose_operations(
        settings=FakeSettings(),
        root=paper_runtime.root,
        binding=paper_runtime.binding,
        slot=slot,
        schedule=paper_runtime.schedule,
        calendar=paper_runtime.calendar,
        mode=OperationsMode.EXTERNAL_PAPER,
        clock=paper_runtime.clock,
        code_commit="d05b3d0",
        bundle_for=bundle_for,
        client=ScriptedVenue().client(),
        marks={f"COMPANY:{key}": Decimal("123.45") for key in SYMBOLS},
    )


def run_through(composition: Any) -> Any:
    """Drive the slot through the real coordinator, then release the transport."""
    try:
        return composition.coordinator.run_due(
            mode=OperationsMode.EXTERNAL_PAPER, plan_and_submit=composition.planner
        )
    finally:
        composition.close()


def health_checks(composition: Any, *, now: str) -> dict[str, Any]:
    """Evaluate the coordinator's gates for this composition, by check name."""
    try:
        report = composition.coordinator.evaluate_health(
            run_id=composition.run_id,
            mode=OperationsMode.EXTERNAL_PAPER,
            account=composition.binding.account_binding_fingerprint,
            now=now,
        )
    finally:
        composition.close()
    return {check.name: check for check in report.checks}


# --------------------------------------------------------------------------- #
# AC1 — no stored snapshot for the session
# --------------------------------------------------------------------------- #


@pytest.mark.integration
def test_a_decision_with_no_stored_snapshot_is_blocked_as_a_missing_input(
    paper_runtime: Any, session: Session
) -> None:
    composition = composed(paper_runtime, now=DECISION_NOW, bundle_for=stored_reader(session))

    outcome = run_through(composition)

    assert str(outcome.report.status) == "BLOCKED"
    assert "REQUIRED_INPUTS_PRESENT: REQUIRED_OPERATIONAL_INPUT_MISSING" in (
        outcome.report.blockers
    )


@pytest.mark.integration
def test_a_decision_with_no_stored_snapshot_never_invokes_the_strategy(
    paper_runtime: Any, session: Session
) -> None:
    composition = composed(paper_runtime, now=DECISION_NOW, bundle_for=stored_reader(session))

    run_through(composition)

    assert composition.planner.outcome is None
    assert StrategyDecisionStore(paper_runtime.root).read(DECISION_SESSION) is None


@pytest.mark.integration
def test_a_decision_with_no_reader_is_blocked_as_a_missing_input(paper_runtime: Any) -> None:
    composition = composed(paper_runtime, now=DECISION_NOW, bundle_for=None)

    checks = health_checks(composition, now=DECISION_NOW)

    assert not checks["REQUIRED_INPUTS_PRESENT"].passed
    assert checks["REQUIRED_INPUTS_PRESENT"].reason_code == Code.REQUIRED_OPERATIONAL_INPUT_MISSING
    assert INPUT_NAME in checks["REQUIRED_INPUTS_PRESENT"].detail


# --------------------------------------------------------------------------- #
# AC2 — the session's snapshot is stored
# --------------------------------------------------------------------------- #


@pytest.mark.integration
def test_a_decision_with_the_sessions_snapshot_passes_both_input_gates(
    paper_runtime: Any, session: Session
) -> None:
    store_cross_section(session, score_date=date.fromisoformat(DECISION_SESSION))
    composition = composed(paper_runtime, now=DECISION_NOW, bundle_for=stored_reader(session))

    checks = health_checks(composition, now=DECISION_NOW)

    assert checks["REQUIRED_INPUTS_PRESENT"].passed
    assert checks["REQUIRED_INPUTS_FRESH"].passed


@pytest.mark.integration
def test_a_decision_records_the_session_and_the_stored_rows_fingerprint(
    paper_runtime: Any, session: Session
) -> None:
    store_cross_section(session, score_date=date.fromisoformat(DECISION_SESSION))
    expected = load_bundle(session, score_date=date.fromisoformat(DECISION_SESSION)).fingerprint()
    composition = composed(paper_runtime, now=DECISION_NOW, bundle_for=stored_reader(session))

    outcome = run_through(composition)

    assert outcome.report.succeeded, outcome.report.blockers
    [recorded] = outcome.report.inputs
    assert recorded.name == INPUT_NAME
    assert recorded.as_of == DECISION_SESSION
    assert recorded.source_fingerprint == expected
    assert recorded.source_fingerprint


@pytest.mark.integration
def test_the_recorded_fingerprint_moves_when_a_stored_row_changes(
    paper_runtime: Any, session: Session
) -> None:
    from data_access import ScoreSnapshot

    store_cross_section(session, score_date=date.fromisoformat(DECISION_SESSION))
    before = composed(paper_runtime, now=DECISION_NOW, bundle_for=stored_reader(session))
    [first] = before.environment.required_inputs()
    before.close()
    row = session.query(ScoreSnapshot).filter_by(company_id=1).one()
    row.final_score = 12.5
    session.flush()
    after = composed(paper_runtime, now=DECISION_NOW, bundle_for=stored_reader(session))

    [second] = after.environment.required_inputs()
    after.close()

    assert first.source_fingerprint != second.source_fingerprint


# --------------------------------------------------------------------------- #
# AC3 — a cross-section from another session
# --------------------------------------------------------------------------- #


@pytest.mark.integration
def test_a_decision_reading_another_sessions_snapshot_is_blocked_as_stale(
    paper_runtime: Any, session: Session
) -> None:
    store_cross_section(session, score_date=date(2026, 10, 29))

    def previous_session(_: str) -> Any:
        return load_bundle(session, score_date=date(2026, 10, 29))

    composition = composed(paper_runtime, now=DECISION_NOW, bundle_for=previous_session)

    outcome = run_through(composition)

    assert str(outcome.report.status) == "BLOCKED"
    assert "REQUIRED_INPUTS_FRESH: STALE_OPERATIONAL_INPUT" in outcome.report.blockers
    assert composition.planner.outcome is None


@pytest.mark.integration
def test_a_cross_section_whose_rows_disagree_with_its_date_is_not_the_session(
    paper_runtime: Any, session: Session
) -> None:
    from dataclasses import replace

    store_cross_section(session, score_date=date.fromisoformat(DECISION_SESSION))

    def relabelled(day: str) -> Any:
        bundle = load_bundle(session, score_date=date.fromisoformat(day))
        moved = replace(bundle.records[0], score_date="2026-10-29")
        return replace(bundle, records=(moved, *bundle.records[1:]))

    composition = composed(paper_runtime, now=DECISION_NOW, bundle_for=relabelled)

    checks = health_checks(composition, now=DECISION_NOW)

    assert not checks["REQUIRED_INPUTS_FRESH"].passed
    assert checks["REQUIRED_INPUTS_FRESH"].reason_code == Code.STALE_OPERATIONAL_INPUT


# --------------------------------------------------------------------------- #
# AC4 — observation and execution declare nothing, and say so
# --------------------------------------------------------------------------- #


@pytest.mark.integration
@pytest.mark.parametrize(
    ("now", "purpose"),
    [(OBSERVATION_NOW, "SESSION_OBSERVATION"), (EXECUTION_NOW, "STRATEGY_EXECUTION")],
)
def test_a_run_with_no_declared_inputs_says_none_were_required(
    paper_runtime: Any, now: str, purpose: str
) -> None:
    composition = composed(paper_runtime, now=now, bundle_for=None)

    checks = health_checks(composition, now=now)

    for name in ("REQUIRED_INPUTS_PRESENT", "REQUIRED_INPUTS_FRESH"):
        assert checks[name].passed
        assert checks[name].detail.startswith(f"no inputs are required for {purpose}")


@pytest.mark.integration
@pytest.mark.parametrize("now", [OBSERVATION_NOW, EXECUTION_NOW])
def test_observation_and_execution_declare_no_inputs(paper_runtime: Any, now: str) -> None:
    def never_read(_: str) -> Any:
        raise AssertionError("a run that is not a decision read the cross-section")

    composition = composed(paper_runtime, now=now, bundle_for=never_read)

    inputs = composition.environment.required_inputs()
    composition.close()

    assert inputs == ()


@pytest.mark.integration
def test_an_observation_run_still_completes_without_any_input(paper_runtime: Any) -> None:
    composition = composed(paper_runtime, now=OBSERVATION_NOW, bundle_for=None)

    outcome = run_through(composition)

    assert outcome.report.succeeded, outcome.report.blockers
    assert outcome.report.inputs == ()


# --------------------------------------------------------------------------- #
# AC5 — the same-session rule is not a seconds window
# --------------------------------------------------------------------------- #


@pytest.mark.integration
def test_the_decision_input_carries_a_session_rule_and_no_seconds_limit(
    paper_runtime: Any, session: Session
) -> None:
    store_cross_section(session, score_date=date.fromisoformat(DECISION_SESSION))
    composition = composed(paper_runtime, now=DECISION_NOW, bundle_for=stored_reader(session))

    [declared] = composition.environment.required_inputs()
    composition.close()

    assert declared.policy == SessionFreshnessPolicy(name=INPUT_NAME, session=DECISION_SESSION)
    assert "max_age_seconds" not in declared.as_json()["policy"]
