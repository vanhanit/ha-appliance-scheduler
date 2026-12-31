"""The log of runs and the figures from it."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.appliance_scheduler.const import DOMAIN
from custom_components.appliance_scheduler.domain.prices import Slot
from custom_components.appliance_scheduler.domain.runs import Run
from custom_components.appliance_scheduler.past_prices import async_past_prices
from custom_components.appliance_scheduler.runlog import RunLog

from .conftest import CONF, NOW, go_to, set_power, wash

pytestmark = pytest.mark.usefixtures("recorder_mock")

type Find = Callable[[str, str], str]


def attributes(hass: HomeAssistant, entity: str) -> dict[str, Any]:
    state = hass.states.get(entity)
    assert state
    return dict(state.attributes)


async def test_history_is_logged_with_costs(
    hass: HomeAssistant, washer: Find, entry: MockConfigEntry
) -> None:
    last = hass.states.get(washer("sensor", "last_run_cost"))
    assert last
    # 1.025 kWh at 20 c from 20:00; at 18:00 the heating costs half
    assert float(last.state) == pytest.approx(0.205, abs=1e-3)
    row = last.attributes["runs"][0]
    assert row["program"] == "Program 1"
    assert (row["offset"], row["scheduled"]) == (-120, False)
    assert row["extra"] == pytest.approx(0.1025, abs=1e-3)
    table = attributes(hass, washer("sensor", "avoidable"))["by_hours"]
    assert [r["hours"] for r in table] == [1, 2, 3, 4, 6, 8, 12]
    offset = hass.states.get(washer("sensor", "ideal_offset"))
    assert offset
    assert float(offset.state) == -120


async def test_changing_the_hours(
    hass: HomeAssistant, washer: Find, entry: MockConfigEntry
) -> None:
    await entry.runtime_data.async_set_hours(1)
    await hass.async_block_till_done()
    state = hass.states.get(washer("select", "hours"))
    assert state
    assert state.state == "1"
    avoidable = hass.states.get(washer("sensor", "avoidable"))
    assert avoidable
    # the last minutes of the program already reach the cheap hour
    assert float(avoidable.state) < 0.01


async def test_new_run_is_added_once(
    hass: HomeAssistant,
    washer: Find,
    freezer: Any,
    runs: list[Run],
    entry: MockConfigEntry,
) -> None:
    log = entry.runtime_data.log
    assert len(log.runs) == 1
    runs.append(wash(NOW + timedelta(minutes=5)))
    set_power(hass, 2000)
    await hass.async_block_till_done()
    await go_to(hass, freezer, NOW + timedelta(minutes=2))
    set_power(hass, 1)
    for minutes in (70, 72, 74, 76):  # idle, then a moment for the recorder
        await go_to(hass, freezer, NOW + timedelta(minutes=minutes))
    assert len(log.runs) == 2
    assert log.runs[0].priced
    assert not log.runs[1].priced  # tomorrow's prices may be missing


async def test_log_survives_a_restart(
    hass: HomeAssistant, washer: Find, entry: MockConfigEntry
) -> None:
    before = entry.runtime_data.log.runs[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    log = RunLog(hass, entry.entry_id)
    await log.async_load()
    assert log.filled
    assert (log.runs[0].run, log.runs[0].program) == (before.run, before.program)


async def test_actions(hass: HomeAssistant, washer: Find, entry: Any) -> None:
    data = {"config_entry_id": entry.entry_id}
    found: Any = await hass.services.async_call(
        DOMAIN, "get_runs", data, blocking=True, return_response=True
    )
    assert len(found["runs"]) == 1
    entry.runtime_data.log.runs[0].asked = NOW - timedelta(days=2, hours=1)
    filled = await hass.services.async_call(
        DOMAIN,
        "fill_log",
        {**data, "start": "2026-12-01"},
        blocking=True,
        return_response=True,
    )
    assert filled == {"runs": 1}
    assert entry.runtime_data.log.runs[0].asked == NOW - timedelta(days=2, hours=1)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "get_runs",
            {"config_entry_id": "x"},
            blocking=True,
            return_response=True,
        )


async def test_dryer_follows_the_washer(
    hass: HomeAssistant, washer: Find, entry: MockConfigEntry
) -> None:
    dryer = MockConfigEntry(
        domain=DOMAIN,
        title="Dryer",
        data={**CONF, "power": "sensor.dryer_power", "after": entry.entry_id},
        unique_id="sensor.dryer_power",
    )
    dryer.add_to_hass(hass)
    assert await hass.config_entries.async_setup(dryer.entry_id)
    await hass.async_block_till_done()
    assert dryer.runtime_data._before is entry.runtime_data
    assert entry.runtime_data._after is dryer.runtime_data
    assert entry.runtime_data._before is None


async def test_prices_from_the_cost_tracker(hass: HomeAssistant) -> None:
    tracker = MockConfigEntry(domain="electricity_cost")
    tracker.add_to_hass(hass)
    price = er.async_get(hass).async_get_or_create(
        "sensor", "electricity_cost", "price", config_entry=tracker
    )
    asked: list[dict[str, Any]] = []

    async def get_prices(call: ServiceCall) -> dict[str, Any]:
        asked.append(dict(call.data))
        rows = [NOW + n * timedelta(minutes=15) for n in range(3)]
        return {"prices": [{"start": r.isoformat(), "buy": 0.1} for r in rows]}

    end = NOW + timedelta(days=70)
    assert await async_past_prices(hass, price.entity_id, NOW, end) == []
    hass.services.async_register(
        "electricity_cost",
        "get_prices",
        get_prices,
        supports_response=SupportsResponse.ONLY,
    )
    found = await async_past_prices(hass, price.entity_id, NOW, end)
    assert len(asked) == 2
    assert found[-1] == Slot(
        NOW + timedelta(minutes=30), NOW + timedelta(minutes=45), 0.1
    )


async def test_prices_from_the_statistics(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    hass.states.async_set("sensor.p", "12", {"unit_of_measurement": "c/kWh"})

    def read(_hass: Any, start: datetime, *_: Any) -> dict[str, Any]:
        rows = [start.timestamp() + n * 3600 for n in (0, 1, 5)]
        return {"sensor.p": [{"start": r, "mean": 12.0} for r in rows]}

    monkeypatch.setattr(
        "custom_components.appliance_scheduler.past_prices.statistics_during_period",
        read,
    )
    found = await async_past_prices(hass, "sensor.p", NOW, NOW + timedelta(hours=9))
    assert [s.start for s in found] == [NOW + timedelta(hours=n) for n in (0, 1, 5)]
    assert all(s.end - s.start == timedelta(hours=1) for s in found)
    assert found[0].price == pytest.approx(0.12)
