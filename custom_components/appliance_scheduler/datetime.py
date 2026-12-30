"""When the appliance may run."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SchedulerEntry
from .entity import SchedulerEntity

PARALLEL_UPDATES = 0
KEYS = ("earliest", "finish_by")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SchedulerEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the window."""
    async_add_entities(WindowTime(entry.runtime_data, key) for key in KEYS)


class WindowTime(SchedulerEntity, DateTimeEntity):
    """The first start, or when the run must have finished."""

    @property
    def native_value(self) -> datetime | None:
        """The time."""
        value: datetime | None = getattr(self.coordinator.memory, self._key)
        return value

    @property
    def _key(self) -> str:
        return str(self.translation_key)

    async def async_set_value(self, value: datetime) -> None:
        """Change the time."""
        await self.coordinator.async_set_window(**{self._key: value})
