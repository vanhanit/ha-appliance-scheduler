"""The plan: when, what it costs and what it saves."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import STATUSES
from .coordinator import SchedulerCoordinator, SchedulerEntry, Snapshot
from .entity import SchedulerEntity

PARALLEL_UPDATES = 0


def _saving(data: Snapshot) -> float | None:
    if data.plan is None or data.plan.cost is None or data.cost_now is None:
        return None
    return round(data.cost_now - data.plan.cost, 3)


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


@dataclass(frozen=True, kw_only=True)
class SchedulerSensorDescription(SensorEntityDescription):
    """How to read a sensor's value."""

    value: Callable[[Snapshot], str | float | datetime | None]
    attributes: Callable[[Snapshot], dict[str, Any]] | None = None
    money: bool = False


SENSORS = (
    SchedulerSensorDescription(
        key="status",
        device_class=SensorDeviceClass.ENUM,
        options=STATUSES,
        value=lambda data: data.status,
    ),
    SchedulerSensorDescription(
        key="planned_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda data: data.plan.start if data.plan else None,
        attributes=lambda data: {
            "forecast": bool(data.plan and data.plan.forecast),
            "timeline": list(data.timeline),
        },
    ),
    SchedulerSensorDescription(
        key="planned_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda data: data.plan.end if data.plan else None,
    ),
    SchedulerSensorDescription(
        key="cost",
        money=True,
        value=lambda data: _rounded(data.plan.cost if data.plan else None),
    ),
    SchedulerSensorDescription(
        key="cost_now", money=True, value=lambda data: _rounded(data.cost_now)
    ),
    SchedulerSensorDescription(key="saving", money=True, value=_saving),
    SchedulerSensorDescription(
        key="energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value=lambda data: _rounded(data.kwh),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SchedulerEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    async_add_entities(
        SchedulerSensor(entry.runtime_data, description) for description in SENSORS
    )


class SchedulerSensor(SchedulerEntity, SensorEntity):
    """A part of the plan."""

    entity_description: SchedulerSensorDescription
    _unrecorded_attributes = frozenset({"timeline"})

    def __init__(
        self, coordinator: SchedulerCoordinator, description: SchedulerSensorDescription
    ) -> None:
        """Set up from the description."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        if description.money:
            self._attr_native_unit_of_measurement = coordinator.hass.config.currency
            self._attr_suggested_display_precision = 3

    @property
    def native_value(self) -> str | float | datetime | None:
        """The value."""
        return self.entity_description.value(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """More about the plan."""
        read = self.entity_description.attributes
        return read(self.coordinator.data) if read else None
