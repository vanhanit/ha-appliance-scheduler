"""A washing machine with a power meter, prices and a frozen clock."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.appliance_scheduler.const import DOMAIN
from custom_components.appliance_scheduler.domain.prices import Slot
from custom_components.appliance_scheduler.domain.runs import Found, Run

pytest_plugins = ["pytest_homeassistant_custom_component"]

NOW = datetime(2026, 12, 30, 20, 0, tzinfo=UTC)
CONF = {
    "power": "sensor.washer_power",
    "price": "sensor.price",
    "start": "select.washer_operation",
    "start_option": "start",
    "remote": "binary_sensor.washer_remote_start",
    "notify": "notify.phone",
}
CHEAP = NOW + timedelta(hours=5)

type Calls = list[ServiceCall]


def set_prices(hass: HomeAssistant, cheap: datetime = CHEAP) -> None:
    """20 c an hour for a day, with one hour at 10 c."""
    first = NOW - timedelta(hours=2)
    rows = [
        {
            "start": (start := first + timedelta(hours=n)).isoformat(),
            "end": (start + timedelta(hours=1)).isoformat(),
            "value": 0.1 if start == cheap else 0.2,
        }
        for n in range(26)
    ]
    hass.states.async_set(
        CONF["price"], "0.2", {"unit_of_measurement": "EUR/kWh", "raw_today": rows}
    )


def set_power(hass: HomeAssistant, watts: float | str) -> None:
    """Set the measured power."""
    hass.states.async_set(
        CONF["power"], str(watts), {"unit_of_measurement": "W", "device_class": "power"}
    )


def set_remote(hass: HomeAssistant, state: str) -> None:
    """Switch remote start."""
    hass.states.async_set(CONF["remote"], state)


def wash(start: datetime, heat: int = 30) -> Run:
    """A run that uses all its power in the first ``heat`` minutes."""
    return Run(start, (2000.0,) * heat + (50.0,) * 30)


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> list[Run]:
    """What the history holds."""
    found = [wash(NOW - timedelta(days=2))]

    async def read(_hass: Any, _entity: str, _start: Any, end: datetime) -> Found:
        return Found(tuple(found), end)

    monkeypatch.setattr(
        "custom_components.appliance_scheduler.coordinator.async_read_runs", read
    )
    return found


@pytest.fixture(autouse=True)
def past_prices(monkeypatch: pytest.MonkeyPatch) -> list[Slot]:
    """The prices of the days before."""
    step = timedelta(hours=1)
    first = NOW - timedelta(days=60)
    slots = [
        Slot(at, at + step, 0.1 if at.hour == 18 else 0.2)
        for n in range(24 * 62)
        if (at := first + n * step)
    ]

    async def read(_hass: Any, _entity: str, start: datetime, end: datetime) -> Any:
        return [s for s in slots if s.end > start and s.start < end]

    monkeypatch.setattr(
        "custom_components.appliance_scheduler.coordinator.async_past_prices", read
    )
    return slots


@pytest.fixture
def entry() -> MockConfigEntry:
    """A config entry for the washing machine."""
    return MockConfigEntry(
        domain=DOMAIN, title="Washer", data=dict(CONF), unique_id=CONF["power"]
    )


@pytest.fixture
def calls(hass: HomeAssistant) -> Calls:
    """The start commands and the notifications."""
    found: Calls = []

    async def record(call: ServiceCall) -> None:
        found.append(call)

    hass.services.async_register("select", "select_option", record)
    hass.services.async_register("notify", "send_message", record)
    return found


@pytest.fixture
async def washer(
    recorder_mock: Any,
    enable_custom_integrations: None,
    hass: HomeAssistant,
    freezer: Any,
    entry: MockConfigEntry,
    runs: list[Run],
) -> Callable[[str, str], str]:
    """Set up the washing machine; returns how to find its entities."""
    freezer.move_to(NOW)
    set_prices(hass)
    set_power(hass, 1)
    set_remote(hass, "on")
    hass.states.async_set(CONF["start"], "x", {"options": ["start", "stop", "wake_up"]})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await go_to(hass, freezer, NOW + timedelta(seconds=40))

    def find(platform: str, key: str) -> str:
        found = er.async_get(hass).async_get_entity_id(
            platform, DOMAIN, f"{entry.entry_id}_{key}"
        )
        assert found, key
        return found

    return find


async def go_to(hass: HomeAssistant, freezer: Any, moment: datetime) -> None:
    """Move the clock and let everything due happen."""
    freezer.move_to(moment)
    async_fire_time_changed(hass, moment)
    await hass.async_block_till_done(wait_background_tasks=False)
