"""Common base of the entities."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SchedulerCoordinator


class SchedulerEntity(CoordinatorEntity[SchedulerCoordinator]):
    """An entity of the appliance's schedule."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SchedulerCoordinator, key: str) -> None:
        """Name the entity by ``key`` (translation key and unique id)."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Appliance Scheduler",
        )
