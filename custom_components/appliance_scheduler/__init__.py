"""Appliance Scheduler: start a washing machine or dryer when it costs least."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import SchedulerCoordinator, SchedulerEntry
from .memory import MemoryStore
from .runlog import RunLog
from .services import async_setup_services

PLATFORMS = [
    Platform.DATETIME,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TEXT,
]


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SchedulerEntry) -> bool:
    """Set up one appliance."""
    store = MemoryStore(hass, entry.entry_id)
    await store.async_load()
    log = RunLog(hass, entry.entry_id)
    await log.async_load()
    coordinator = SchedulerCoordinator(hass, entry, store, log)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SchedulerEntry) -> bool:
    """Unload; keep what was learned."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_shutdown()
        await entry.runtime_data.store.async_save_now()
        await entry.runtime_data.log.async_save_now()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: SchedulerEntry) -> None:
    """Forget the programs and the runs."""
    await MemoryStore(hass, entry.entry_id).async_remove()
    await RunLog(hass, entry.entry_id).async_remove()
