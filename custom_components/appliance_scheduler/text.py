"""The name of the chosen program."""

from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.const import EntityCategory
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
    """Add the name."""
    async_add_entities([ProgramName(entry.runtime_data, "program_name")])


class ProgramName(SchedulerEntity, TextEntity):
    """Names the chosen program; the name of another one merges the two."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_max = 40

    @property
    def native_value(self) -> str:
        """The name."""
        program = self.coordinator.program
        return program.name if program else ""

    async def async_set_value(self, value: str) -> None:
        """Change the name."""
        await self.coordinator.async_name(value)
