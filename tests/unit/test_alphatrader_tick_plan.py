"""What the scheduler tick decides to run, as a pure function of clock, calendar and config.

The calendar is the real operational calendar, so a holiday or a month end here
is the exchange's, not one typed into the test.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import pytest

from stock_screener.cli import _runtime_schedule
from stock_screener.paper_runtime.operational_calendar import operational_calendar

if TYPE_CHECKING:
    from types import ModuleType

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "alphatrader_tick.py"
NEW_YORK = ZoneInfo("America/New_York")


def _load() -> ModuleType:
    if "alphatrader_tick" in sys.modules:
        return sys.modules["alphatrader_tick"]
    spec = importlib.util.spec_from_file_location("alphatrader_tick", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["alphatrader_tick"] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import alphatrader_tick as tick
else:
    tick = _load()
CALENDAR = operational_calendar()
RUN_DUE = ("paper-ops", "run-due", "--mode", "OBSERVE_ONLY")
RUN_DAILY = ("run-daily", "--skip-fundamentals")


def _ny(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp).replace(tzinfo=NEW_YORK)


def _plan(now: datetime, mode: str = "OBSERVE_ONLY") -> tick.TickPlan:
    return tick.plan_tick(now, CALENDAR, tick.OperatorConfig(mode=mode))


@pytest.mark.unit
def test_ordinary_session_at_noon_runs_run_due_for_the_observation() -> None:
    plan = _plan(_ny("2026-12-15T12:00:20"))

    assert (plan.commands, plan.purpose, plan.session) == (
        (RUN_DUE,),
        "SESSION_OBSERVATION",
        "2026-12-15",
    )


@pytest.mark.unit
def test_ordinary_session_at_the_execution_time_runs_nothing() -> None:
    plan = _plan(_ny("2026-12-15T09:35:00"))

    assert plan.commands == ()


@pytest.mark.unit
def test_last_session_of_the_month_at_the_close_runs_run_daily_then_run_due() -> None:
    plan = _plan(_ny("2026-12-31T16:00:05"))

    assert (plan.commands, plan.purpose) == ((RUN_DAILY, RUN_DUE), "STRATEGY_DECISION")


@pytest.mark.unit
def test_last_session_of_the_month_holds_no_observation_at_noon() -> None:
    plan = _plan(_ny("2026-12-31T12:00:00"))

    assert plan.commands == ()


@pytest.mark.unit
def test_session_after_the_month_end_runs_run_due_for_the_execution() -> None:
    plan = _plan(_ny("2027-01-04T09:35:01"))

    assert (plan.commands, plan.purpose, plan.session) == (
        (RUN_DUE,),
        "STRATEGY_EXECUTION",
        "2027-01-04",
    )


@pytest.mark.unit
def test_session_after_the_month_end_still_observes_at_noon() -> None:
    plan = _plan(_ny("2027-01-04T12:00:00"))

    assert (plan.commands, plan.purpose) == ((RUN_DUE,), "SESSION_OBSERVATION")


@pytest.mark.unit
@pytest.mark.parametrize("clock", ["09:35:00", "12:00:00", "16:00:00"])
def test_weekend_runs_nothing(clock: str) -> None:
    plan = _plan(_ny(f"2026-12-19T{clock}"))

    assert (plan.commands, plan.reason) == ((), "nothing due: not a market session")


@pytest.mark.unit
@pytest.mark.parametrize("clock", ["09:35:00", "12:00:00", "16:00:00"])
def test_market_holiday_runs_nothing(clock: str) -> None:
    plan = _plan(_ny(f"2026-12-25T{clock}"))

    assert (plan.commands, plan.reason) == ((), "nothing due: not a market session")


@pytest.mark.unit
@pytest.mark.parametrize(
    "stamp",
    [
        "2026-12-15T11:59:59",  # just before the observation
        "2026-12-15T14:00:00",  # the observation window has closed
        "2026-12-15T16:00:00",  # not a month end, so no decision
        "2026-12-31T16:30:00",  # the decision window has closed
        "2027-01-04T10:00:00",  # the execution window has closed
    ],
)
def test_time_outside_every_window_runs_nothing(stamp: str) -> None:
    plan = _plan(_ny(stamp))

    assert (plan.commands, plan.reason) == ((), "nothing due: no slot is open")


@pytest.mark.unit
@pytest.mark.parametrize(
    ("utc", "expected"),
    [
        # Thursday 2026-10-29 is EDT (UTC-4): 16:00 UTC is 12:00 New York.
        ("2026-10-29T16:00:00", "SESSION_OBSERVATION"),
        # Monday 2026-11-02 is EST (UTC-5): 16:00 UTC is 11:00, too early...
        ("2026-11-02T16:00:00", ""),
        # ...and 17:00 UTC is the 12:00 observation.
        ("2026-11-02T17:00:00", "SESSION_OBSERVATION"),
        # Friday 2027-03-12 is EST (UTC-5): 16:00 UTC is 11:00, too early...
        ("2027-03-12T16:00:00", ""),
        # ...and 17:00 UTC is the 12:00 observation.
        ("2027-03-12T17:00:00", "SESSION_OBSERVATION"),
        # Monday 2027-03-15 is EDT (UTC-4): 16:00 UTC is already 12:00...
        ("2027-03-15T16:00:00", "SESSION_OBSERVATION"),
        # ...and 18:00 UTC is 14:00, after it closed.
        ("2027-03-15T18:00:00", ""),
    ],
)
def test_slots_follow_new_york_time_on_both_sides_of_a_dst_change(utc: str, expected: str) -> None:
    plan = _plan(datetime.fromisoformat(utc).replace(tzinfo=UTC))

    assert plan.purpose == expected


@pytest.mark.unit
def test_month_end_decision_before_the_autumn_dst_change_is_at_the_edt_close() -> None:
    plan = _plan(datetime(2026, 10, 30, 20, 0, 5, tzinfo=UTC))

    assert (plan.commands, plan.session) == ((RUN_DAILY, RUN_DUE), "2026-10-30")


@pytest.mark.unit
def test_an_instant_past_the_calendar_is_refused() -> None:
    plan = _plan(_ny("2028-04-03T12:00:00"))

    assert (plan.commands, plan.refusal.split(":")[0]) == ((), "CALENDAR_EXHAUSTED")


@pytest.mark.unit
def test_the_configured_mode_is_passed_to_run_due() -> None:
    plan = _plan(_ny("2026-12-15T12:00:00"), mode="EXTERNAL_PAPER")

    assert plan.commands == (("paper-ops", "run-due", "--mode", "EXTERNAL_PAPER"),)


@pytest.mark.unit
def test_a_naive_instant_is_refused() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        naive = datetime(2026, 12, 15, 12)  # noqa: DTZ001 - the naive instant is the input under test
        tick.plan_tick(naive, CALENDAR, tick.OperatorConfig())


@pytest.mark.unit
def test_the_tick_schedule_is_the_one_run_due_builds() -> None:
    assert tick.tick_schedule(CALENDAR) == _runtime_schedule(CALENDAR)


@pytest.mark.unit
def test_an_empty_config_is_observe_only_with_no_alert_command() -> None:
    assert tick.parse_config("") == tick.OperatorConfig("OBSERVE_ONLY", ())


@pytest.mark.unit
def test_config_reads_mode_and_alert_command() -> None:
    config = tick.parse_config('mode = "EXTERNAL_PAPER"\nalert_command = ["/bin/notify", "-q"]\n')

    assert config == tick.OperatorConfig("EXTERNAL_PAPER", ("/bin/notify", "-q"))


@pytest.mark.unit
@pytest.mark.parametrize("mode", ["LIVE", "observe_only", "LOCAL_DETERMINISTIC_PAPER", ""])
def test_a_mode_other_than_the_two_paper_modes_is_refused(mode: str) -> None:
    with pytest.raises(tick.ConfigError, match="must be OBSERVE_ONLY or EXTERNAL_PAPER"):
        tick.parse_config(f'mode = "{mode}"\n')


@pytest.mark.unit
@pytest.mark.parametrize(
    "line",
    ['alert_command = "/bin/notify -q"', "alert_command = [1]", 'alert_command = [""]'],
)
def test_an_alert_command_that_is_not_a_list_of_strings_is_refused(line: str) -> None:
    with pytest.raises(tick.ConfigError, match="list of non-empty strings"):
        tick.parse_config(line + "\n")


@pytest.mark.unit
def test_an_empty_alert_command_is_refused() -> None:
    with pytest.raises(tick.ConfigError, match="alert_command is empty"):
        tick.parse_config("alert_command = []\n")


@pytest.mark.unit
def test_an_unknown_config_key_is_refused() -> None:
    with pytest.raises(tick.ConfigError, match="unknown key"):
        tick.parse_config('alert_comand = ["/bin/notify"]\n')


@pytest.mark.unit
def test_config_that_is_not_toml_is_refused() -> None:
    with pytest.raises(tick.ConfigError, match="not valid TOML"):
        tick.parse_config("mode = \n")


@pytest.mark.unit
def test_redactor_removes_every_secret_including_one_inside_another() -> None:
    redact = tick.Redactor(["abc", "xxabcxx", ""])

    assert redact("key=xxabcxx other=abc") == "key=[REDACTED] other=[REDACTED]"
