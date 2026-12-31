"""From choosing a window to a running machine."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.appliance_scheduler import coordinator as module
from custom_components.appliance_scheduler.domain.runs import Run

from .conftest import (
    CHEAP,
    CONF,
    NOW,
    Calls,
    go_to,
    set_power,
    set_prices,
    set_remote,
    wash,
)

# the recorder has to be there before Home Assistant
pytestmark = pytest.mark.usefixtures("recorder_mock")

type Find = Callable[[str, str], str]


def value(hass: HomeAssistant, find: Find, key: str, platform: str = "sensor") -> str:
    state = hass.states.get(find(platform, key))
    assert state
    return state.state


async def call(
    hass: HomeAssistant, domain: str, service: str, entity: str, **data: Any
) -> None:
    # select.select_option is taken over by the test
    component = hass.data["entity_components"][domain].get_entity(entity)
    method = {
        "turn_on": "async_turn_on",
        "turn_off": "async_turn_off",
        "set_value": "async_set_value",
        "select_option": "async_select_option",
    }[service]
    await getattr(component, method)(*data.values())
    await hass.async_block_till_done(wait_background_tasks=False)


async def set_window(
    hass: HomeAssistant, find: Find, earliest: datetime, finish: datetime
) -> None:
    for key, moment in (("earliest", earliest), ("finish_by", finish)):
        await call(hass, "datetime", "set_value", find("datetime", key), value=moment)


async def schedule(hass: HomeAssistant, find: Find) -> None:
    await call(hass, "switch", "turn_on", find("switch", "schedule"))


def commands(calls: Calls) -> list[str]:
    return [c.data["option"] for c in calls if c.domain == "select"]


def told(calls: Calls) -> list[str]:
    return [c.data["message"] for c in calls if c.domain == "notify"]


@pytest.fixture
async def window(hass: HomeAssistant, washer: Find) -> Find:
    await set_window(hass, washer, NOW, NOW + timedelta(hours=11))
    return washer


async def test_plan_is_shown_before_it_is_scheduled(
    hass: HomeAssistant, window: Find, calls: Calls, freezer: Any
) -> None:
    assert value(hass, window, "status") == "ready"
    assert value(hass, window, "planned_start") == CHEAP.isoformat()
    # 1.0 kWh in the first half hour, 0.025 after it
    assert float(value(hass, window, "cost")) == pytest.approx(0.102, abs=0.001)
    assert float(value(hass, window, "saving")) == pytest.approx(0.102, abs=0.001)
    assert float(value(hass, window, "energy")) == pytest.approx(1.025)
    state = hass.states.get(window("sensor", "planned_start"))
    assert state
    powers = {t["start"]: t["power"] for t in state.attributes["timeline"]}
    assert powers[CHEAP.isoformat()] == 1025
    assert sum(powers.values()) == 1025
    await go_to(hass, freezer, CHEAP)
    assert not commands(calls)


async def test_starts_at_the_planned_minute(
    hass: HomeAssistant, window: Find, calls: Calls, freezer: Any
) -> None:
    await schedule(hass, window)
    assert value(hass, window, "status") == "scheduled"
    await go_to(hass, freezer, CHEAP - timedelta(seconds=20))
    assert not commands(calls)
    await go_to(hass, freezer, CHEAP)
    assert commands(calls) == ["start"]
    assert value(hass, window, "status") == "starting"
    set_power(hass, 90)
    await hass.async_block_till_done()
    await go_to(hass, freezer, CHEAP + timedelta(seconds=21))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert value(hass, window, "status") == "running"
    assert value(hass, window, "schedule", "switch") == "off"
    assert not told(calls)


async def test_new_prices_move_the_start(
    hass: HomeAssistant, window: Find, calls: Calls
) -> None:
    await schedule(hass, window)
    later = CHEAP + timedelta(hours=2)
    set_prices(hass, later)
    await hass.async_block_till_done()
    assert value(hass, window, "planned_start") == later.isoformat()


async def test_tries_again_after_waking_it_then_tells(
    hass: HomeAssistant,
    window: Find,
    calls: Calls,
    freezer: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def never(_self: Any) -> bool:
        return False

    monkeypatch.setattr(module.SchedulerCoordinator, "_async_wait", never)
    monkeypatch.setattr(module, "WAKE_WAIT_S", 0)
    await schedule(hass, window)
    await go_to(hass, freezer, CHEAP)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert commands(calls) == ["start", "wake_up", "start"]
    assert len(told(calls)) == 1
    assert value(hass, window, "status") == "failed"
    assert value(hass, window, "schedule", "switch") == "off"


async def test_remote_start_off(
    hass: HomeAssistant, window: Find, calls: Calls, freezer: Any
) -> None:
    set_remote(hass, "off")
    await hass.async_block_till_done()
    assert value(hass, window, "status") == "remote_off"
    with pytest.raises(ServiceValidationError):
        await schedule(hass, window)
    set_remote(hass, "on")
    await schedule(hass, window)
    # somebody opens the door
    set_remote(hass, "off")
    await hass.async_block_till_done()
    await go_to(hass, freezer, NOW + timedelta(minutes=5))
    assert len(told(calls)) == 1
    await go_to(hass, freezer, CHEAP)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not commands(calls)
    assert value(hass, window, "status") == "failed"


async def test_switched_on_is_not_running(
    hass: HomeAssistant, window: Find, freezer: Any
) -> None:
    at = NOW + timedelta(minutes=5)
    for seconds, watts in ((0, 59), (5, 13), (40, 9)):  # a dryer that wakes up
        await go_to(hass, freezer, at + timedelta(seconds=seconds))
        set_power(hass, watts)
        await hass.async_block_till_done()
    await go_to(hass, freezer, at + timedelta(minutes=5))
    assert value(hass, window, "status") == "ready"
    await schedule(hass, window)
    assert value(hass, window, "status") == "scheduled"


async def test_started_by_hand(
    hass: HomeAssistant, window: Find, calls: Calls, freezer: Any
) -> None:
    await schedule(hass, window)
    set_power(hass, 90)
    await hass.async_block_till_done()
    await go_to(hass, freezer, NOW + timedelta(minutes=2))
    assert value(hass, window, "schedule", "switch") == "off"
    with pytest.raises(ServiceValidationError):
        await schedule(hass, window)


async def test_cancelled(
    hass: HomeAssistant, window: Find, calls: Calls, freezer: Any
) -> None:
    await schedule(hass, window)
    await call(hass, "switch", "turn_off", window("switch", "schedule"))
    await go_to(hass, freezer, CHEAP)
    assert not commands(calls)


async def test_without_prices_it_starts_at_the_last_moment(
    hass: HomeAssistant, window: Find, calls: Calls, freezer: Any
) -> None:
    await schedule(hass, window)
    hass.states.async_set(CONF["price"], "unavailable")
    await hass.async_block_till_done()
    last = NOW + timedelta(hours=10)
    assert value(hass, window, "planned_start") == last.isoformat()
    assert value(hass, window, "cost") == "unknown"
    await go_to(hass, freezer, last)
    assert commands(calls) == ["start"]
    await call(hass, "switch", "turn_off", window("switch", "schedule"))


async def test_program_that_does_not_fit(
    hass: HomeAssistant, washer: Find, calls: Calls
) -> None:
    await set_window(hass, washer, NOW, NOW + timedelta(minutes=30))
    assert value(hass, washer, "status") == "no_plan"
    with pytest.raises(ServiceValidationError):
        await schedule(hass, washer)


async def test_passed_window_moves_to_the_next_day(
    hass: HomeAssistant, washer: Find, freezer: Any
) -> None:
    await set_window(hass, washer, NOW + timedelta(hours=1), NOW + timedelta(hours=10))
    await go_to(hass, freezer, NOW + timedelta(hours=10, minutes=1))
    day = timedelta(days=1)
    earliest, finish = NOW + timedelta(hours=1) + day, NOW + timedelta(hours=10) + day
    assert value(hass, washer, "earliest", "datetime") == earliest.isoformat()
    assert value(hass, washer, "finish_by", "datetime") == finish.isoformat()


async def test_schedule_survives_a_restart(
    hass: HomeAssistant,
    window: Find,
    entry: MockConfigEntry,
    calls: Calls,
    freezer: Any,
) -> None:
    await schedule(hass, window)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert value(hass, window, "status") == "scheduled"
    await go_to(hass, freezer, CHEAP)
    assert commands(calls) == ["start"]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_too_late_after_a_long_restart(
    hass: HomeAssistant,
    window: Find,
    entry: MockConfigEntry,
    calls: Calls,
    freezer: Any,
) -> None:
    await schedule(hass, window)
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.move_to(NOW + timedelta(hours=10, minutes=30))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert not commands(calls)
    assert len(told(calls)) == 1
    assert value(hass, window, "status") == "failed"


async def test_learns_after_a_run_and_names_and_merges(
    hass: HomeAssistant, washer: Find, runs: list[Run], freezer: Any
) -> None:
    select, name = washer("select", "program"), washer("text", "program_name")
    await call(hass, "text", "set_value", name, value="AI 40")
    set_power(hass, 2000)
    await hass.async_block_till_done()
    await go_to(hass, freezer, NOW + timedelta(seconds=70))
    assert value(hass, washer, "status") == "running"
    runs.append(wash(NOW + timedelta(minutes=1), heat=60))
    set_power(hass, 1)
    await hass.async_block_till_done()
    await go_to(hass, freezer, NOW + timedelta(minutes=4))
    await go_to(hass, freezer, NOW + timedelta(minutes=6))
    assert value(hass, washer, "status") != "running"
    state = hass.states.get(select)
    assert state
    assert state.attributes["options"] == [
        "AI 40 · 1.0 kWh · 1 h 0 min",
        "Program 2 · 2.0 kWh · 1 h 30 min",
    ]
    assert state.state.startswith("AI 40")
    await call(
        hass, "select", "select_option", select, option=state.attributes["options"][1]
    )
    await call(hass, "text", "set_value", name, value="ai 40 ")
    state = hass.states.get(select)
    assert state
    assert state.attributes["options"] == ["ai 40 · 1.5 kWh · 1 h 15 min"]


async def test_rare_programs_are_hidden(
    hass: HomeAssistant, washer: Find, runs: list[Run], entry: MockConfigEntry
) -> None:
    coordinator = entry.runtime_data
    old = [wash(NOW - timedelta(days=30 - n), heat=h) for n, h in enumerate((60, 90))]
    runs[:] = [*old, old[1].__class__(NOW - timedelta(days=20), old[1].watts)]
    coordinator.memory.last_run = None
    await coordinator._async_learn_now()
    await hass.async_block_till_done()
    state = hass.states.get(washer("select", "program"))
    assert state
    # the chosen one, and the one that ran twice
    assert [p["runs"] for p in state.attributes["programs"]] == [1, 2]
    assert len(state.attributes["options"]) == 2
    assert len(coordinator.memory.programs) == 3


async def test_diagnostics(
    hass: HomeAssistant, washer: Find, entry: MockConfigEntry
) -> None:
    from custom_components.appliance_scheduler.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    found = await async_get_config_entry_diagnostics(hass, entry)
    assert found["snapshot"]["status"]
    assert found["memory"]["programs"]
