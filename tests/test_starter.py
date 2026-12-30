"""Every kind of start entity."""

from __future__ import annotations

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
import pytest

from custom_components.appliance_scheduler.starter import Starter


async def yes() -> bool:
    return True


async def pause() -> None:
    return None


@pytest.mark.parametrize(
    ("entity", "service"),
    [
        ("button.washer", "press"),
        ("switch.washer", "turn_on"),
        ("script.washer", "turn_on"),
    ],
)
async def test_other_entities(hass: HomeAssistant, entity: str, service: str) -> None:
    calls: list[ServiceCall] = []

    async def record(call: ServiceCall) -> None:
        calls.append(call)

    hass.services.async_register(entity.split(".", maxsplit=1)[0], service, record)
    assert await Starter(hass, {"start": entity}).async_start(yes, pause)
    assert [call.data for call in calls] == [{"entity_id": entity}]


async def test_refused_command_is_tried_again(hass: HomeAssistant) -> None:
    tries = []

    async def refuse_once(call: ServiceCall) -> None:
        tries.append(call)
        if len(tries) == 1:
            raise HomeAssistantError("asleep")

    hass.services.async_register("button", "press", refuse_once)
    assert await Starter(hass, {"start": "button.washer"}).async_start(yes, pause)
    assert len(tries) == 2
