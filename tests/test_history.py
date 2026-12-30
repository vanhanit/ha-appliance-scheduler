"""Reading the runs from a real recorder."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.appliance_scheduler import history

from .conftest import CONF, NOW, set_power

POWER = CONF["power"]


async def record(
    hass: HomeAssistant, freezer: Any, steps: list[tuple[int, float]]
) -> datetime:
    at = NOW
    for minutes, watts in steps:
        freezer.move_to(at)
        set_power(hass, watts)
        await hass.async_block_till_done()
        at += timedelta(minutes=minutes)
    freezer.move_to(at)
    await async_wait_recording_done(hass)
    return at


async def test_reads_the_runs(
    recorder_mock: Any, hass: HomeAssistant, freezer: Any
) -> None:
    end = await record(
        hass, freezer, [(50, 1), (20, 2000), (30, 100), (90, 1), (30, 500)]
    )
    found = await history.async_read_runs(hass, POWER, NOW, end)
    (run,) = found.runs
    assert run.start == NOW + timedelta(minutes=50)
    assert run.minutes == 50
    assert run.watts[0] == 2000
    # the second one has not ended
    assert found.read_from == NOW + timedelta(minutes=190)


async def test_quiet_hours_are_not_read(
    recorder_mock: Any, hass: HomeAssistant, freezer: Any, monkeypatch: Any
) -> None:
    end = await record(hass, freezer, [(190, 1), (30, 500), (200, 1)])
    highest = [1, 1, 1, 500, 1, 1, 1]
    async_import_statistics(
        hass,
        {
            "source": "recorder",
            "statistic_id": POWER,
            "name": None,
            "unit_of_measurement": "W",
            "unit_class": "power",
            "has_mean": True,
            "mean_type": 1,
            "has_sum": False,
        },
        [
            {"start": NOW + timedelta(hours=n), "mean": 1, "min": 0, "max": value}
            for n, value in enumerate(highest)
        ],
    )
    await async_wait_recording_done(hass)
    read: list[tuple[datetime, datetime]] = []
    original = history._samples

    def spy(hass: Any, entity: Any, unit: Any, start: Any, stop: Any) -> Any:
        read.append((start, stop))
        return original(hass, entity, unit, start, stop)

    monkeypatch.setattr(history, "_samples", spy)
    found = await history.async_read_runs(hass, POWER, NOW - timedelta(days=90), end)
    assert [run.minutes for run in found.runs] == [30]
    assert read == [(NOW + timedelta(hours=3), NOW + timedelta(hours=5))]
