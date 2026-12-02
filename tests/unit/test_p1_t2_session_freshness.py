"""P1-T2 — an input that is fresh for exactly one market session.

The decision's score cross-section either describes the session being decided
or it does not. These pin that rule as stated, with no seconds window.
"""

from __future__ import annotations

import pytest

from stock_screener.paper_operations import (
    Code,
    OperationalInput,
    OperationsError,
    SessionFreshnessPolicy,
)

DECISION_SESSION = "2026-10-30"
DECISION_NOW = "2026-10-30T20:00:30+00:00"
INPUT_NAME = "compounder_score_cross_section"


@pytest.mark.unit
def test_a_same_session_input_is_fresh_whatever_the_clock_says() -> None:
    row = OperationalInput(
        name=INPUT_NAME,
        as_of=DECISION_SESSION,
        source_fingerprint="f" * 64,
        policy=SessionFreshnessPolicy(name=INPUT_NAME, session=DECISION_SESSION),
    )

    assert row.is_fresh("2027-03-01T00:00:00+00:00")


@pytest.mark.unit
@pytest.mark.parametrize("as_of", ["2026-10-29", "", "2026-10-29,2026-10-30"])
def test_an_input_for_any_other_session_is_not_fresh(as_of: str) -> None:
    row = OperationalInput(
        name=INPUT_NAME,
        as_of=as_of,
        source_fingerprint="f" * 64,
        policy=SessionFreshnessPolicy(name=INPUT_NAME, session=DECISION_SESSION),
    )

    with pytest.raises(OperationsError, match=Code.STALE_OPERATIONAL_INPUT):
        row.require_fresh(DECISION_NOW)


@pytest.mark.unit
def test_a_same_session_rule_must_name_a_session() -> None:
    with pytest.raises(OperationsError, match=Code.INVALID_FRESHNESS_POLICY):
        SessionFreshnessPolicy(name=INPUT_NAME, session="")
