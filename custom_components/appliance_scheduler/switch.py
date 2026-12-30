"""Start by itself at the planned time."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SchedulerEntry
from .entity import SchedulerEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SchedulerEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switch."""
    async_add_entities([ScheduleSwitch(entry.runtime_data, "schedule")])


class ScheduleSwitch(SchedulerEntity, SwitchEntity):
    """On while a start is planned; off again when the appliance has started."""

    @property
    def is_on(self) -> bool:
        """Whether it will start by itself."""
        return self.coordinator.memory.scheduled

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Plan the start."""
        await self.coordinator.async_schedule()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Do not start."""
        await self.coordinator.async_cancel()
