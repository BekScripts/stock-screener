"""The systemd units shipped for the scheduler tick.

They are templates installed by hand on the operations machine, so what can be
checked here is that they parse, fire at the schedule's own times in New York
time, never fire late, and carry no path from anyone's machine.
"""

from __future__ import annotations

import configparser
import re
from pathlib import Path

import pytest

from stock_screener.cli import _runtime_schedule
from stock_screener.paper_operations.strategy_schedule import RunPurpose
from stock_screener.paper_runtime.operational_calendar import operational_calendar

UNITS = Path(__file__).resolve().parents[2] / "scripts" / "systemd"
SERVICE = UNITS / "alphatrader-tick.service"
#: The pre-open scoring step (P2-T11): a step of the tick, not a runtime slot.
PRESCORE = UNITS / "alphatrader-tick-prescore.timer"
# The tick's timers only. The digest's timer (P2-T7) is not a slot and is
# checked in its own test.
TIMERS = sorted(UNITS.glob("alphatrader-tick-*.timer"))
PLACEHOLDERS = {"@USER@", "@REPO@", "@UV@", "@CONFIG@", "@LOG_DIR@"}
ON_CALENDAR = re.compile(r"^Mon\.\.Fri \*-\*-\* (\d\d:\d\d):00 America/New_York$")


def _parse(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str  # type: ignore[assignment,method-assign] # systemd keys are case-sensitive
    parser.read_string(path.read_text(encoding="utf-8"), source=str(path))
    return parser


@pytest.mark.integration
def test_there_is_one_timer_per_slot_time_and_one_for_the_pre_open_step() -> None:
    assert [p.name for p in TIMERS] == [
        "alphatrader-tick-decision.timer",
        "alphatrader-tick-execution.timer",
        "alphatrader-tick-observation.timer",
        "alphatrader-tick-prescore.timer",
    ]


@pytest.mark.integration
@pytest.mark.parametrize("path", [SERVICE, *TIMERS], ids=lambda p: p.name)
def test_unit_file_parses(path: Path) -> None:
    parser = _parse(path)

    assert "Unit" in parser


@pytest.mark.integration
@pytest.mark.parametrize("path", TIMERS, ids=lambda p: p.name)
def test_every_timer_names_new_york_and_never_fires_late(path: Path) -> None:
    timer = _parse(path)["Timer"]

    assert ON_CALENDAR.match(timer["OnCalendar"]), timer["OnCalendar"]
    assert timer["Persistent"] == "false"
    assert timer["Unit"] == SERVICE.name


@pytest.mark.integration
def test_the_prescore_timer_fires_at_half_past_eight_and_no_slot_does() -> None:
    schedule = _runtime_schedule(operational_calendar())
    match = ON_CALENDAR.match(_parse(PRESCORE)["Timer"]["OnCalendar"])
    assert match is not None

    assert match.group(1) == "08:30"
    assert match.group(1) not in {schedule.time_of_day(purpose) for purpose in RunPurpose}


@pytest.mark.integration
def test_the_other_timers_fire_at_the_times_run_due_schedules() -> None:
    schedule = _runtime_schedule(operational_calendar())
    fired = set()
    for path in TIMERS:
        if path == PRESCORE:
            continue
        match = ON_CALENDAR.match(_parse(path)["Timer"]["OnCalendar"])
        assert match is not None
        fired.add(match.group(1))

    assert fired == {schedule.time_of_day(purpose) for purpose in RunPurpose}


@pytest.mark.integration
@pytest.mark.parametrize("path", [SERVICE, *TIMERS], ids=lambda p: p.name)
def test_no_path_from_a_real_machine_appears(path: Path) -> None:
    text = path.read_text(encoding="utf-8")

    assert not re.search(r"/(Users|home|root)/", text)


@pytest.mark.integration
def test_the_service_is_an_unprivileged_oneshot_built_from_placeholders() -> None:
    service = _parse(SERVICE)["Service"]
    used = set(re.findall(r"@[A-Z_]+@", SERVICE.read_text(encoding="utf-8")))

    assert service["Type"] == "oneshot"
    assert service["User"] == "@USER@"
    assert service["ExecStart"].startswith("@UV@ run --frozen python scripts/alphatrader_tick.py")
    assert used == PLACEHOLDERS
