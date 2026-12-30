"""Setting up and changing an appliance."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.appliance_scheduler.const import DOMAIN

from .conftest import CONF

pytestmark = pytest.mark.usefixtures("recorder_mock", "enable_custom_integrations")
FOLDER = Path(__file__).parent.parent / "custom_components" / DOMAIN


async def test_add_twice(hass: HomeAssistant, runs: Any) -> None:
    for expected in (FlowResultType.CREATE_ENTRY, FlowResultType.ABORT):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["type"] is FlowResultType.FORM
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"name": "Washer", **CONF}
        )
        assert result["type"] is expected
        await hass.async_block_till_done()
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert (entry.title, entry.data) == ("Washer", CONF)


async def test_reconfigure(
    hass: HomeAssistant, runs: Any, entry: MockConfigEntry
) -> None:
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    changed = {**CONF, "start": "button.washer"}
    del changed["notify"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], changed)
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == changed
    await hass.async_block_till_done()


def test_translations_are_complete() -> None:
    def keys(item: Any, path: str = "") -> set[str]:
        if not isinstance(item, dict):
            return {path}
        return set().union(*(keys(v, f"{path}.{k}") for k, v in item.items()))

    texts = [
        keys(json.loads((FOLDER / name).read_text()))
        for name in ("strings.json", "translations/en.json", "translations/sv.json")
    ]
    assert texts[0] == texts[1] == texts[2]
