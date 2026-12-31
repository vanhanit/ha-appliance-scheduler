"""Which program is in the machine, and how far the report moves the runs."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SchedulerEntry
from .domain.report import HOURS
from .entity import SchedulerEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SchedulerEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the program."""
    async_add_entities(
        [
            ProgramSelect(entry.runtime_data, "program"),
            HoursSelect(entry.runtime_data, "hours"),
        ]
    )


class ProgramSelect(SchedulerEntity, SelectEntity):
    """The learned programs."""

    _unrecorded_attributes = frozenset({"programs"})

    @property
    def options(self) -> list[str]:
        """The programs."""
        return [self.coordinator.label(p) for p in self.coordinator.programs]

    @property
    def current_option(self) -> str | None:
        """The chosen program."""
        program = self.coordinator.program
        return self.coordinator.label(program) if program else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """How often and when each program ran, to recognise them."""
        return {
            "programs": [
                {
                    "label": self.coordinator.label(program),
                    "runs": program.count,
                    "last": program.last.isoformat(),
                }
                for program in self.coordinator.programs
            ]
        }

    async def async_select_option(self, option: str) -> None:
        """Choose a program."""
        for program in self.coordinator.programs:
            if self.coordinator.label(program) == option:
                await self.coordinator.async_choose(program.number)
                return


class HoursSelect(SchedulerEntity, SelectEntity):
    """How far the report moves the runs, in hours."""

    _attr_entity_category = EntityCategory.CONFIG

    @property
    def options(self) -> list[str]:
        """The limits to choose from."""
        return [str(hours) for hours in HOURS]

    @property
    def current_option(self) -> str:
        """The chosen limit."""
        return str(self.coordinator.hours)

    async def async_select_option(self, option: str) -> None:
        """Choose a limit."""
        await self.coordinator.async_set_hours(int(option))
