"""Which program is in the machine."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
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
    """Add the program."""
    async_add_entities([ProgramSelect(entry.runtime_data, "program")])


class ProgramSelect(SchedulerEntity, SelectEntity):
    """The learned programs."""

    @property
    def options(self) -> list[str]:
        """The programs."""
        return [self.coordinator.label(p) for p in self.coordinator.programs]

    @property
    def current_option(self) -> str | None:
        """The chosen program."""
        program = self.coordinator.program
        return self.coordinator.label(program) if program else None

    async def async_select_option(self, option: str) -> None:
        """Choose a program."""
        for program in self.coordinator.programs:
            if self.coordinator.label(program) == option:
                await self.coordinator.async_choose(program.number)
                return
